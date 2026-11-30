"""Formular-Bedienfenster (BF2): ein `Bedienfenster` mit Formular (QFormLayout) für Lager, Last, Wärme, Kontakt
und Werkstoff – ersetzt die modalen Dialoge.

* Das Fenster öffnet sich zuerst, die Flächen werden danach (oder währenddessen) im 3D-Bild gewählt; Drehen und Zoomen
  geht immer. Die Auswahlzeile oben zeigt „Flächen: 2 gewählt“, `bei_auswahl` wird bei jeder Änderung der Auswahl gerufen.
* `formular` ist das Widget mit dem QFormLayout `form`; alte Dialogcodes (`layout.addRow(...)`) laufen dort unverändert.
* `uebernehmen_setzen(fn)`: `fn()` legt an bzw. ändert; Rückgabe False = Eingabe ungültig, das Fenster bleibt offen.
* OK/Anwenden sind gesperrt, solange ein geprüftes Feld ungültig ist (`schutz`) oder keine Fläche gewählt ist
  (`flaechen_noetig`)."""
from PySide6.QtWidgets import QFormLayout, QLabel, QWidget

from src.ui.bedienfenster import Bedienfenster


class _Knoepfe:
    """Stellvertreter für den OK-Knopf von `guard_dialog`: sperrt beide Knöpfe des Fensters gemeinsam."""

    def __init__(self, fenster):
        self._f = fenster

    def setEnabled(self, an):                                      # noqa: N802 – Qt-Name
        self._f._eingabe_gueltig = bool(an)
        self._f.knoepfe_pruefen()


class FormularFenster(Bedienfenster):
    """Bedienfenster mit Formular; Näheres im Modulkopf."""

    def __init__(self, hauptfenster, name, titel, ansicht=None, breite=400, **kw):
        super().__init__(hauptfenster, name, titel, ansicht=ansicht, breite=breite, **kw)
        self.formular = QWidget()
        self.formular.setWindowTitle(titel)                       # Tests/Hilfen erkennen das Fenster am Titel
        self.form = QFormLayout(self.formular)
        self.form.setContentsMargins(0, 0, 0, 0)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.inhalt.addWidget(self.formular)
        self.meldung = QLabel("")                                 # kurze Meldung statt Meldungsfenster (rot)
        self.meldung.setWordWrap(True)
        self.meldung.setStyleSheet("color: #c0392b;")
        self.meldung.setVisible(False)
        self.inhalt.addWidget(self.meldung)
        self.bei_auswahl = None                                    # Funktion ohne Argumente: Auswahl im 3D-Bild hat sich geändert
        self.bearbeitet = None                                     # Schlüssel der Randbedingung/Nr. des Kontakts im Änderungsmodus
        self._uebernehmen = None
        self._abbruch = None
        self._eingabe_gueltig = True
        self._flaechen_ok = None                                   # Funktion → bool: genug Flächen gewählt?

    # ------------------------------------------------------------------ Verdrahtung
    def uebernehmen_setzen(self, fn, abbruch=None):
        """`fn()` bei OK/Anwenden/Enter (False = ungültig, Fenster bleibt), `abbruch()` bei Abbrechen/Esc/×."""
        self._uebernehmen = fn
        self._abbruch = abbruch

    def schutz(self, felder, gruppen=()):
        """Felder prüfen wie `guard_dialog` (rot, Tooltip) und beide Knöpfe sperren, solange ein Feld ungültig ist; `gruppen`
        siehe `guard_dialog` (z. B. Kraft Vektor 0;0;0 sofort rot)."""
        from src.ui.input_check import guard_dialog
        return guard_dialog(_Knoepfe(self), felder, gruppen)

    def flaechen_noetig(self, fn):
        """OK/Anwenden nur, solange `fn()` wahr ist (z. B. mindestens eine Fläche gewählt)."""
        self._flaechen_ok = fn
        self.knoepfe_pruefen()

    def knoepfe_pruefen(self):
        an = self._eingabe_gueltig and (self._flaechen_ok is None or bool(self._flaechen_ok()))
        for k in (self.ok_knopf, self.anwenden_knopf):
            if k is not None:
                k.setEnabled(an)

    def melden(self, text=""):
        """Meldung im Fenster zeigen (leer = ausblenden)."""
        self.meldung.setText(text or "")
        self.meldung.setVisible(bool(text))

    # ------------------------------------------------------------------ Bedienfenster
    def anwenden(self):
        if self._uebernehmen is None:
            return True
        self.melden("")
        return self._uebernehmen()

    def abbrechen(self):
        if self._abbruch is not None:
            self._abbruch()

    def schliessen(self):
        """Schließen und vom Hauptfenster lösen: ein geschlossenes Fenster bleibt sonst als verstecktes Kind im Hauptfenster
        (würde von Suchen nach Feldern des Hauptfensters mitgefunden). Das Python-Objekt lebt weiter, solange es jemand hält."""
        super().schliessen()
        try:
            self.setParent(None, self.windowFlags())
        except RuntimeError:                                        # schon zerstört
            pass

    def auswahl_geaendert(self):
        if self.bei_auswahl is not None:
            self.bei_auswahl()
        self.knoepfe_pruefen()
