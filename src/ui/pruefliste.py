"""Prüfliste vor dem Rechnen (UX1, Plan A.7 Vorschlag 1): fehlende Lager, fehlende Last, Kontakt ohne Fläche, zu großer
Suchabstand, zu feines Netz – statt einzelner Popups eine Liste mit „Zeigen“ (springt zur Stelle) und „Beheben“ (wo es
einen sicheren Handgriff gibt). „Trotzdem rechnen“ lässt die Rechnung laufen, „Zurück“ und „Zeigen“ nicht."""
from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QToolButton, QVBoxLayout, QWidget

from src.ui.bedienfenster import Bedienfenster

STUFEN = {"fehler": ("✖", "#d6372f", "Fehler"), "warnung": ("⚠", "#e0a800", "Warnung"), "hinweis": ("ℹ", "#4a90d9", "Hinweis")}


class Pruefpunkt:
    """Eine Zeile der Prüfliste. `zeigen`: Reiter (0…6) oder Funktion; `beheben`: (Knopftext, Funktion) oder None."""

    def __init__(self, stufe, text, zeigen=None, beheben=None):
        self.stufe, self.text, self.zeigen, self.beheben = stufe, text, zeigen, beheben


def anleitung_fuer(p):
    """Kurze Anleitung „So geht's“ zu einem Prüfpunkt (UI3): wo im Programm man etwas ändert. Ein Prüfpunkt kann sie selbst
    mitbringen (`anleitung`); sonst richtet sie sich nach dem Text und dem Reiter."""
    if getattr(p, "anleitung", None):
        return p.anleitung
    t = p.text
    if "Keine Lagerung" in t:
        return ("Reiter „Lasten & Lager“: eine Fläche im 3D-Bild anklicken (sie wird orange), im Band „Lager“ wählen, "
                "Art „Fest“ einstellen, OK.")
    if "Keine Last" in t:
        return ("Reiter „Lasten & Lager“: eine Fläche im 3D-Bild anklicken, im Band „Last“ wählen, Art und Betrag "
                "eintragen, OK.")
    if "frei bewegen" in t:
        return ("Das Bauteil hält nirgends. Setzen Sie ein Lager auf eine seiner Flächen (Reiter „Lasten & Lager“) oder "
                "verbinden Sie es über einen Kontakt (Reiter „Werkstoffe & Kontakte“) mit einem festgehaltenen Bauteil.")
    if "Kontakt" in t or "überschneiden" in t:
        return ("Reiter „Werkstoffe & Kontakte“: den Kontakt im Modellbaum doppelklicken und Flächen, Art oder Suchabstand "
                "anpassen – oder die Bauteile in der Geometrie auseinanderschieben.")
    if "Werkstoff" in t or "E-Modul" in t:
        return "Reiter „Werkstoffe & Kontakte“: das Bauteil im Modellbaum doppelklicken und einen Werkstoff wählen."
    if "Netz" in t or "Voxel" in t:
        return "Reiter „Netz & Modus“: Feinheit ändern (gröber = schneller, weniger Speicher) und das Netz neu erzeugen."
    if "Eigenschaftsfeld" in t or "noch nicht übernommen" in t:
        return "Im Eigenschaftsfeld unter dem Modellbaum auf „Anwenden“ drücken."
    return {1: "Reiter „Werkstoffe & Kontakte“ öffnen und den Eintrag im Modellbaum doppelklicken.",
            2: "Reiter „Lasten & Lager“ öffnen und den Eintrag im Modellbaum doppelklicken.",
            3: "Reiter „Netz & Modus“ öffnen und dort die Einstellung ändern."}.get(
        p.zeigen if isinstance(p.zeigen, int) else -1, "Klicken Sie auf „Zeigen“, dann sehen Sie die Stelle im Programm.")


def kurz_text(p):
    """Kurzer Titel eines Prüfpunkts für die Liste (UI3): `p.kurz`, sonst der Text bis zum ersten „:“ bzw. „ (“, höchstens ~70
    Zeichen. Der volle Text steht hinter dem Info-Knopf der Zeile."""
    if getattr(p, "kurz", None):
        return p.kurz
    t = p.text.strip()
    tief, schnitt = 0, None                          # erstes „: “ / „ (“ außerhalb von „…“ (Namen wie „Baugr: stange“)
    for i, ch in enumerate(t):
        if ch == "„":
            tief += 1
        elif ch == "“":
            tief = max(0, tief - 1)
        elif tief == 0 and 8 <= i <= 90 and (t.startswith(": ", i) or t.startswith(" (", i)):
            schnitt = i
            break
    if schnitt is None:
        i = t.find(". ")
        schnitt = i if 8 <= i <= 90 else None
    if schnitt is not None:
        t = t[:schnitt]
    if len(t) > 90:
        t = t[:87].rsplit(" ", 1)[0] + " …"
    return t


class _Zeile(QFrame):
    """Zeile der Liste: ein Klick darauf zeigt die Stelle (die Liste bleibt offen)."""

    def __init__(self, bei_klick):
        super().__init__()
        self._bei_klick = bei_klick
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, ev):                      # noqa: N802 – Qt-Name
        if ev.button() == Qt.LeftButton:
            self._bei_klick()
        super().mousePressEvent(ev)


class PruefListe(Bedienfenster):
    """Prüfliste als schwebendes, nicht modales Bedienfenster (UI3). Ergebnis über `aktion`: "rechnen",
    "zeigen" oder "abbrechen". `bei_rechnen` wird bei „Trotzdem rechnen“ gerufen (nach dem Schließen); so hängt kein Lauf
    an einem modalen Dialog, und das 3D-Bild bleibt bedienbar.

    `neu_pruefen` (Funktion ohne Argumente → Liste von Prüfpunkten): solange das Fenster offen ist, wird im Hintergrund alle
    `PRUEF_INTERVALL_MS` neu geprüft; behobene Punkte verschwinden von selbst, neue erscheinen. „Zeigen“ und der Klick auf
    eine Zeile lassen die Liste offen – man ändert etwas und sieht gleich, ob es gereicht hat."""

    PRUEF_INTERVALL_MS = 1500

    def __init__(self, parent, punkte, titel="Vor dem Rechnen prüfen", bei_rechnen=None, neu_pruefen=None):
        super().__init__(parent, "pruefliste", titel, ansicht=getattr(parent, "plotter", None), knoepfe=(), breite=470)
        self.punkte, self.aktion = list(punkte), "abbrechen"
        self.bei_rechnen = bei_rechnen
        self.neu_pruefen = neu_pruefen
        self.zeilen = []
        self._anleitungen = {}
        self._info_offen = set()                          # Texte der Punkte, deren Info offen ist
        self._gewaehlt = None                             # Text des angeklickten Punkts (bleibt beim Neuaufbau markiert)
        hinweis = QLabel("Klick auf einen Punkt zeigt die Stelle · „i“ erklärt · Behobenes verschwindet von selbst.")
        hinweis.setWordWrap(True)
        hinweis.setStyleSheet("color: #8a97a5;")
        self.inhalt.addWidget(hinweis)
        self.kopfzeile = QLabel("Diese Punkte sollten Sie vor dem Rechnen ansehen:")
        self.inhalt.addWidget(self.kopfzeile)
        self._liste_w = QWidget()                         # Zeilen in einem Rollbereich: lange Listen bleiben bedienbar
        self._liste_lay = QVBoxLayout(self._liste_w)
        self._liste_lay.setContentsMargins(0, 0, 4, 0)
        self._rolle = QScrollArea()
        self._rolle.setWidgetResizable(True)
        self._rolle.setFrameShape(QFrame.NoFrame)
        self._rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._rolle.setWidget(self._liste_w)
        self.inhalt.addWidget(self._rolle)
        unten = QHBoxLayout()
        unten.addStretch(1)
        self.rechnen_btn = QPushButton("Trotzdem rechnen")
        self.abbrechen_btn = QPushButton("Zurück")
        self.abbrechen_btn.setToolTip("Liste schließen, nicht rechnen (Esc)")
        self.rechnen_btn.setMinimumWidth(130)
        self.abbrechen_btn.setMinimumWidth(92)
        self.rechnen_btn.clicked.connect(lambda *_: self._ende("rechnen"))
        self.abbrechen_btn.clicked.connect(lambda *_: self._ende("abbrechen"))
        unten.addWidget(self.rechnen_btn)
        unten.addWidget(self.abbrechen_btn)
        self.inhalt.addLayout(unten)
        self._zeilen_aufbauen()
        self._timer = QTimer(self)
        self._timer.setInterval(self.PRUEF_INTERVALL_MS)
        self._timer.timeout.connect(self.nachpruefen)

    # ------------------------------------------------------------------ Zeilen
    def _zeilen_aufbauen(self):
        """Zeilen aus `self.punkte` neu aufbauen (Auswahl über den Text erhalten) und die Knöpfe unten anpassen."""
        for i in reversed(range(self._liste_lay.count())):
            it = self._liste_lay.takeAt(i)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.zeilen, self._anleitungen = [], {}
        for p in self.punkte:
            zeichen, farbe, name = STUFEN.get(p.stufe, STUFEN["hinweis"])
            rahmen = _Zeile(lambda p=p: self._anklicken(p))
            rahmen.setObjectName("pruefzeile")
            rahmen.setFrameShape(QFrame.StyledPanel)
            aussen = QVBoxLayout(rahmen)
            aussen.setContentsMargins(6, 4, 6, 4)
            kopf = QWidget()
            hl = QHBoxLayout(kopf)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(6)
            aussen.addWidget(kopf)
            detail = QLabel(p.text + "<br><br><b>So geht's:</b> " + anleitung_fuer(p))
            detail.setTextFormat(Qt.RichText)
            detail.setWordWrap(True)
            detail.setStyleSheet("color: #8fb8e8;")
            detail.setVisible(p.text in self._info_offen)
            aussen.addWidget(detail)
            ic = QLabel(f"<span style='color:{farbe};font-size:16px'>{zeichen}</span>")
            ic.setTextFormat(Qt.RichText)
            ic.setToolTip(name)
            txt = QLabel(kurz_text(p))
            txt.setWordWrap(True)
            txt.setMinimumWidth(120)
            hl.addWidget(ic)
            hl.addWidget(txt, 1)
            info = QToolButton()
            info.setText("i")
            info.setCheckable(True)
            info.setChecked(p.text in self._info_offen)
            info.setToolTip("Ausführliche Meldung und „So geht's“ ein-/ausblenden")
            info.setFixedSize(20, 20)
            info.setStyleSheet("QToolButton { border: 1px solid #8fb8e8; border-radius: 10px; font-weight: bold; "
                               "font-style: italic; color: #8fb8e8; } QToolButton:checked { background: #2d4a6b; }")
            info.toggled.connect(lambda an, p=p, d=detail: self._info_umschalten(p, d, an))
            hl.addWidget(info)
            knoepfe = {"info": info}
            if p.beheben is not None:
                b = QPushButton(p.beheben[0])
                b.setToolTip(p.beheben[0])
                b.clicked.connect(lambda *_, p=p: self._beheben(p))
                hl.addWidget(b)
                knoepfe["beheben"] = b
            if p.text == self._gewaehlt:
                rahmen.setStyleSheet("QFrame#pruefzeile { border: 2px solid #4a90d9; }")
            self._liste_lay.addWidget(rahmen)
            self.zeilen.append((p, txt, knoepfe))
            self._anleitungen[id(p)] = (rahmen, detail)
        breite = 470 - 40
        self._liste_w.setFixedWidth(breite)
        hoehe = (self._liste_lay.heightForWidth(breite) if self._liste_lay.hasHeightForWidth()
                 else self._liste_w.sizeHint().height())
        self._rolle.setFixedHeight(int(min(max(hoehe, self._liste_w.sizeHint().height(), 40) + 6, 340)))
        self._liste_w.setMinimumWidth(0)
        self._liste_w.setMaximumWidth(16777215)
        offen = [p for p in self.punkte if p.stufe in ("fehler", "warnung")]
        if not self.punkte:
            self.kopfzeile.setText("✔ Alles in Ordnung – es gibt nichts mehr zu beheben.")
        elif not offen:
            self.kopfzeile.setText("✔ Nichts Kritisches mehr. Diese Hinweise dürfen Sie ansehen:")
        else:
            self.kopfzeile.setText("Diese Punkte sollten Sie vor dem Rechnen ansehen:")
        fehler = any(p.stufe == "fehler" for p in self.punkte)
        self.rechnen_btn.setText("Rechnen" if not offen else "Trotzdem rechnen")
        self.rechnen_btn.setVisible(not fehler)           # U128: bei einem Fehler (z. B. „Keine Lagerung“) gibt es kein „Trotzdem“
        self.rechnen_btn.setDefault(not fehler)
        self.abbrechen_btn.setDefault(fehler)
        self.adjustSize()

    def nachpruefen(self):
        """Im Hintergrund neu prüfen: behobene Punkte verschwinden, neue erscheinen. True, wenn sich die Liste geändert hat."""
        if self.neu_pruefen is None or not self.isVisible():
            return False
        try:
            neu = list(self.neu_pruefen())
        except Exception:                                 # noqa: BLE001 – die Nachprüfung darf nie stören
            return False
        if [(p.stufe, p.text) for p in neu] == [(p.stufe, p.text) for p in self.punkte]:
            return False
        if self._gewaehlt is not None and not any(p.text == self._gewaehlt for p in neu):
            self._gewaehlt = None                         # der angeklickte Punkt ist behoben
        self.punkte = neu
        self._zeilen_aufbauen()
        return True

    def zeigen(self):
        super().zeigen()
        if self.neu_pruefen is not None:
            self._timer.start()
        return self

    def schliessen(self):
        self._timer.stop()
        super().schliessen()

    # ------------------------------------------------------------------ Bedienung
    def auswahl_geaendert(self):                          # Stellvertreter: die Liste hängt nicht an der Flächenwahl
        return None

    def anwenden(self):                                   # Enter: „Trotzdem rechnen“ (nur wenn es den Knopf gibt)
        if not self.rechnen_btn.isHidden():
            self._ende("rechnen")
        return True

    def abbrechen(self):                                  # Esc, „×“
        if self.aktion != "zeigen":
            self.aktion = "abbrechen"

    def _ende(self, aktion):
        self.aktion = aktion
        self.schliessen()
        if aktion == "rechnen" and callable(self.bei_rechnen):
            self.bei_rechnen()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.anwenden()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _info_umschalten(self, p, detail, an):
        (self._info_offen.add if an else self._info_offen.discard)(p.text)
        detail.setVisible(an)
        self._rolle.setFixedHeight(min(self._rolle.height() + (detail.sizeHint().height() if an else 0), 340))
        self.adjustSize()

    def _anklicken(self, p):
        """Klick auf die Zeile oder „Zeigen“: Zeile markieren, „So geht's“ einblenden, an die Stelle springen – die Liste
        bleibt offen und prüft im Hintergrund, ob der Punkt behoben ist."""
        self._gewaehlt = p.text
        self.aktion = "zeigen"
        for q in self.punkte:
            if id(q) not in self._anleitungen:
                continue
            rahmen, _detail = self._anleitungen[id(q)]
            an = q is p
            rahmen.setStyleSheet("QFrame#pruefzeile { border: 2px solid #4a90d9; }" if an else "")
        self.adjustSize()
        try:
            if callable(p.zeigen):
                p.zeigen()
            elif p.zeigen is not None and hasattr(self.parent(), "set_reiter"):
                self.parent().set_reiter(int(p.zeigen))
        except Exception:                               # noqa: BLE001 – das Zeigen ist nur eine Hilfe
            pass

    def _zeigen(self, p):
        self.aktion = "zeigen"
        self._anklicken(p)

    def _beheben(self, p):
        """Handgriff ausführen und sofort nachprüfen (der Punkt verschwindet, wenn er behoben ist)."""
        p.beheben[1]()
        for q, txt, knoepfe in self.zeilen:
            if q is p:
                txt.setText("✔ " + kurz_text(q) + " – wird geprüft …")
                if "beheben" in knoepfe:
                    knoepfe["beheben"].setEnabled(False)
        if not self.nachpruefen():
            for q, txt, knoepfe in self.zeilen:
                if q is p:
                    txt.setText("✔ " + kurz_text(q) + " – behoben")
