"""Einsteigertutorial (EL1, v5.1.0, dokumentation/53_einsteiger.md).

Führt einen Anfänger ohne Vorwissen Schritt für Schritt durch das Programm. Je Schritt bleibt der beschriebene Bereich hell,
alles andere wird abgedunkelt (Overlay), dazu ein kurzer Text. Sechs Teile, einzeln startbar (Hilfe → Einführung
anzeigen): Erststart, Reiter-Führung, Modus-Erklärung, Vergleich, CAD-Fenster (STL-Import, Geometrie anpassen), Beispiel.

Aufbau
* `Schritt`        – Titel, Text, Ziele (Bereiche, die hell bleiben), Hauptknöpfe (orange umrandet), Fenster, Vorbereitung.
* `Overlay`        – eigenes, durchscheinendes Fenster über dem Fenster, das gerade erklärt wird (auch über der 3D-Ansicht,
                     die ein eigenes Fenster der Grafikbibliothek ist). Es fängt alle Mausklicks ab, damit während der
                     Führung nichts versehentlich ausgelöst wird (zum Beispiel „Rechnen“); bedient wird nur über die Karte.
* `Fuehrung`       – Ablauf eines Teils: Weiter, Zurück, Abbruch; stellt Reiter und Modus am Ende wieder her.
* Zustand „Einführung gesehen“ liegt lokal in den Einstellungen des Programms, nie in einem Projekt.
Die Führung rechnet nie; das Beispiel zeigt die gespeicherte Rechnung (beispiele/kragbalken/)."""
import atexit
import json
import os
import re
import shutil
import tempfile

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget)

REPO = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
BEISPIEL_ORDNER = os.path.join(REPO, "beispiele", "kragbalken")
BEISPIEL_PROJEKT = os.path.join(BEISPIEL_ORDNER, "Kragbalken.json")
BEISPIEL_DATEN = os.path.join(BEISPIEL_ORDNER, "beispiel.json")
KK_ORDNER = os.path.join(REPO, "beispiele", "kuehlkoerper")          # TM7/WG1: Beispiel „Kühlkörper mit Leistungsbaustein“ (Temperatur)
KK_PROJEKT = "Kuehlkoerper.json"
SH_ORDNER = os.path.join(REPO, "beispiele", "schnapphaken")           # BS1/RW1: Beispiel „Schnapphaken“ (Kontakt mit Reibung)
SH_PROJEKT = "Schnapphaken.json"
# HT1: STL-Übung der Mitmach-Führung – aus der eigenen Lochplatte erzeugt (tests/erzeuge_beispiel_stl.py), wird mitgeliefert
STL_UEBUNG = os.path.join(REPO, "beispiele", "lochplatte", "Lochplatte_STL.stl")

SCHLUESSEL_GESEHEN = "einfuehrung/gesehen"
TEILE = [("erststart", "Erststart (komplette Einführung)"),
         ("reiter", "Reiter-Führung"),
         ("modus", "Modus-Erklärung"),
         ("vergleich", "Vergleich"),
         ("cad", "CAD-Fenster (STL-Import, Geometrie anpassen)"),
         ("beispiel", "Beispiel (Kragbalken)"),
         ("temperatur", "Temperatur (Beispiel Kühlkörper mit Leistungsbaustein)"),
         ("schnapphaken", "Kontakt mit Reibung (Beispiel Schnapphaken)"),
         ("arbeitsweise", "Bedienung und Arbeitsweise (Best Practices)"),
         ("mitmachen", "Mitmach-Führung am Kragbalken (komplett)"),
         ("mitmachen_1", "Mitmachen 1: Werkstoff und Lasten"),
         ("mitmachen_2", "Mitmachen 2: Netz und Rechnen"),
         ("mitmachen_3", "Mitmachen 3: Ergebnisse, Geometrie, Bericht")]
TEIL_NAMEN = dict(TEILE)

ABDUNKELN = QColor(0, 0, 0, 175)
FANG = QColor(0, 0, 0, 1)                       # fast unsichtbar, aber nicht durchlässig: fängt Klicks im hellen Bereich ab
RAHMEN = QColor("#4da3ff")
HAUPT = QColor("#ffb020")


# ------------------------------------------------------------------------------------------------ Zustand (lokal)
def _einstellungen(win):
    """Einstellungsdatei des Programms (in Testläufen die Testdatei, siehe `ProjektIOMixin._recent_settings`)."""
    f = getattr(win, "_recent_settings", None)
    if f is not None:
        return f()
    from PySide6.QtCore import QSettings
    from src import appdaten
    return appdaten.einstellungen()


def einfuehrung_gesehen(win):
    """True, wenn die Einführung schon einmal angezeigt wurde."""
    return str(_einstellungen(win).value(SCHLUESSEL_GESEHEN, "false")).lower() in ("true", "1")


def setze_gesehen(win, wert=True):
    st = _einstellungen(win)
    st.setValue(SCHLUESSEL_GESEHEN, bool(wert))
    st.sync()


# ------------------------------------------------------------------------------------------------ Schritte
class Schritt:
    """Ein Schritt der Führung.
    tipp    – Hinweis zur Arbeitsweise (Best Practice), eigenes Feld unter dem Text
    ziele   – Funktion (Führung) → Liste von Widgets (oder QRect im Fenster), die hell bleiben
    haupt   – ebenso, orange umrandet (der wichtigste Knopf)
    fenster – Funktion (Führung) → Fenster, über dem das Overlay liegt (None = Hauptfenster)
    vorher  – Funktion (Führung), die vor dem Zeigen den Zustand herstellt (Reiter, Modus, Fenster öffnen)
    aufgabe, merke, bedingung – Mitmach-Schritt (siehe `__init__`)"""

    def __init__(self, kennung, titel, text, ziele=None, haupt=None, fenster=None, vorher=None, teil="", tipp="",
                 aufgabe="", merke=None, bedingung=None):
        self.kennung, self.titel, self.text, self.tipp = kennung, titel, text, tipp
        self.ziele, self.haupt, self.fenster, self.vorher, self.teil = ziele, haupt, fenster, vorher, teil
        # EW1 Mitmach-Führung: `aufgabe` = was der Nutzer selbst tun soll; „Weiter“ wird erst frei, wenn `bedingung(c, merk)` wahr ist
        # (`merke(c)` hält vor dem Zeigen den Ausgangszustand fest). Alles abgedunkelt wird dabei nicht: der Nutzer bedient das Programm.
        self.aufgabe, self.merke, self.bedingung = aufgabe, merke, bedingung


def satzanzahl(text):
    """Anzahl der Sätze eines Textes (Satzende = . ! ? vor Leerraum oder Ende; Zahlen mit Komma, keine Abkürzungen im Text)."""
    return len(re.findall(r"[.!?][)“\"]?(?:\s|$)", text.strip()))


def _alle(*namen):
    """Widgets des Hauptfensters nach Attributnamen (fehlende werden übersprungen)."""
    return lambda c: [getattr(c.win, n) for n in namen if getattr(c.win, n, None) is not None]


def _erstes_sichtbares(*namen):
    """Das erste der Widgets, das gerade sichtbar ist (die Ergebnisart erscheint erst, wenn es ein Ergebnis gibt)."""
    def f(c):
        for n in namen:
            w = getattr(c.win, n, None)
            if w is not None and w.isVisibleTo(c.win):
                return [w]
        return []
    return f


def _reiter_ziele(k):
    """Ziele eines Reiters: der Reiter selbst, die Gruppen des Bandes und (wo vorhanden) das Dock rechts."""
    def f(c):
        w = c.win
        from src.ui.ribbon import SCHLUESSEL
        z = [w.step_bar.buttons[SCHLUESSEL[k]]]
        z += [g for g, _l, tabs, m in w.ribbon._groups
              if tabs is not None and k in tabs and (m is None or m == w.modus) and g.isVisibleTo(w)]
        if k in DOCK_REITER:
            z.append(w.main_dock)
        return z
    return f


DOCK_REITER = (0, 1, 2, 5, 6)                   # Reiter, bei denen das Dock (Modellbaum bzw. Ergebnisart) mitgezeigt wird
NUR_RAPID = ('netz_rapid', 'netz_voxelize', 'rechnen_topologie')   # Schilder, die ohne Rapid entfallen
KOPF_SCHILDER = {"reiter_geometrie", "reiter_werkstoffe", "reiter_lasten", "reiter_netz", "reiter_rechnen", "reiter_ergebnisse",
                 "reiter_bericht"}               # EW2: Schilder zu den 7 Reitern stehen direkt unter den Reitern (dürfen das Band verdecken)
MAX_WOERTER = 40                                # EW1: kein Schild der Einführung hat mehr Wörter (Doku 53)


def _reiter_knopf(k):
    """Nur der Reiterknopf in der Leiste oben (für das erste Schild eines Reiters)."""
    def f(c):
        from src.ui.ribbon import SCHLUESSEL
        return [c.win.step_bar.buttons[SCHLUESSEL[k]]]
    return f


def _dock(c):
    return [c.win.main_dock]


def _ansicht(c):
    return [c.win.central_stack]


def _ergebnisart(c):
    """Auswahl „Ergebnisart“ (erscheint erst mit einem Ergebnis; sonst das ganze Dock rechts)."""
    return _erstes_sichtbares("result_combo")(c) or [c.win.main_dock]


# EW1: viele kleine Schilder statt eines Textblocks je Reiter. Je Schild 1–2 Funktionen in 1–2 kurzen Sätzen, der helle Rahmen liegt
# genau auf dem Gemeinten (alle genannten Knöpfe), der orange Rahmen auf dem wichtigsten. Höchstens 7 Schilder je Reiter.
# (Kennung, Titel, Text, Ziele (Funktion), Haupt (Funktion), Modus vor dem Zeigen)
REITER_SCHILDER = [
    [   # 1 Geometrie
        ("geometrie", "1 · Geometrie",
         "Hier kommt Ihr Bauteil ins Programm. Die sieben Reiter sind zugleich der Ablauf einer Rechnung: von links nach rechts abarbeiten.",
         _reiter_knopf(0), _reiter_knopf(0), "schnell"),
        ("geometrie_import", "CAD importieren",
         "„CAD importieren“ lädt STEP-Dateien, auch Baugruppen. STL oder OBJ öffnen vorher ein Fenster, das Ebenen und Zylinder im Netz erkennt.",
         _alle("import_btn"), _alle("import_btn"), "schnell"),
        ("geometrie_baum", "Modellbaum",
         "Jedes Bauteil, jede Randbedingung und jeder Kontakt steht im Modellbaum. Ein Klick wählt den Eintrag und zeigt ihn im Bild.",
         _dock, _dock, "schnell"),
        ("geometrie_messen", "Messen",
         "„Messen“ liefert Abstände, Winkel und Radien: Rechtsklick auf Punkte, Flächen oder Kanten im Bild.",
         _alle("measure_btn"), _alle("measure_btn"), "schnell"),
        ("geometrie_anpassen", "Modell ändern",
         "„Modell austauschen“ ersetzt die Geometrie und behält Lager und Lasten. „Geometrie anpassen“ ändert Bohrungen, Rundungen und Wandstärken.",
         _alle("swap_btn", "geo_edit_btn"), _alle("geo_edit_btn"), "schnell"),
    ],
    [   # 2 Werkstoffe & Kontakte
        ("werkstoffe", "2 · Werkstoffe & Kontakte",
         "Jedes Bauteil braucht einen Werkstoff. In Baugruppen legen Sie außerdem fest, wie sich Bauteile berühren.",
         _reiter_knopf(1), _reiter_knopf(1), "schnell"),
        ("werkstoffe_werkstoff", "Werkstoff und Bezugstemperatur",
         "„Werkstoff wählen“ öffnet die Bibliothek oder die Eingabe eigener Kennwerte. „Bezug 23 °C“ legt die Bezugstemperatur fest "
         "(Standard 23 °C): Bei ihr ist das Bauteil spannungsfrei, Wärmedehnung und Temperaturrechnung beziehen sich darauf.",
         _alle("material_btn", "bezug_btn"), _alle("material_btn"), "schnell"),
        ("werkstoffe_kontakte", "Kontakte",
         "„Kontakte erkennen“ findet berührende Bauteile, „Kontakt anlegen“ und „Kontakt löschen“ pflegen die Liste. Die Art wählen Sie im Modellbaum. Einen Kontakt „ausschalten“ Sie mit „Kontakt löschen“; "
         "„Kontakte erkennen“ legt ihn wieder an.",
         _alle("contact_detect_btn", "contact_btn", "contact_del_btn"), _alle("contact_detect_btn"), "schnell"),
    ],
    [   # 3 Lasten & Lager
        ("lasten", "3 · Lasten & Lager",
         "Hier legen Sie fest, wo das Bauteil gehalten wird und wo Kräfte angreifen.",
         _reiter_knopf(2), _reiter_knopf(2), "schnell"),
        ("lasten_auswahl", "Flächen wählen",
         "Linksklick wählt eine Fläche, Strg erweitert die Auswahl, Doppelklick wählt die ganze Flächenkette. Rechtsklick öffnet „Lager/Kraft/Druck hier“.",
         _ansicht, _ansicht, "schnell"),
        ("lasten_lager_last", "Lager und Last",
         "„Lager“ hält Flächen fest, „Last“ bringt Kraft, Druck, Moment oder Verschiebung auf. Beide erscheinen farbig im Bild und im Modellbaum: "
         "Lager grün, Lasten rot (mit Pfeil), Wärme orange; gelb ist die Fläche, die Sie gerade im Modellbaum angeklickt haben.",
         _alle("support_btn", "force_btn"), _alle("support_btn", "force_btn"), "schnell"),
        ("lasten_schwerkraft", "Schwerkraft",
         "„Schwerkraft“ wirkt auf das ganze Modell, ohne Flächenwahl.",
         _alle("gravity_btn"), _alle("gravity_btn"), "schnell"),
        ("lasten_lastfaelle", "Lastfälle",
         "„Lastfall hinzufügen“ legt eine weitere Spalte im Modellbaum an, „Lastfall entfernen“ löscht die letzte. So rechnen Sie mehrere Belastungen in einem Projekt.",
         _alle("add_case_btn", "del_case_btn"), _alle("add_case_btn"), "schnell"),
        ("lasten_materialstudie", "Materialstudie",
         "„Materialstudie …“ rechnet dieselben Lasten mit mehreren Werkstoffen: je Werkstoff entsteht ein eigener Lastfall. "
         "„Werkstoff je Lastfall“ ändert einzelne Werkstoffe.",
         _alle("materialstudie_anlegen_btn", "lf_werkstoff_btn"), _alle("materialstudie_anlegen_btn"), "schnell"),
        ("lasten_lastschritte", "Lastschritte",
         "„Lastschritte“ bringen beliebige Lasten nacheinander auf, nicht nur Schrauben. Das hilft bei Kontakt und großen Verformungen.",
         _alle("schritte_btn"), _alle("schritte_btn"), "schnell"),
    ],
    [   # 4 Netz & Modus
        ("netz", "4 · Netz & Modus",
         "Hier entsteht das Rechennetz. Es gibt eines für Rapid (Voxel) und eines für Exact (Tetraeder); den Modus wechseln Sie oben rechts.",
         _reiter_knopf(3), _reiter_knopf(3), "schnell"),
        ("netz_rapid", "Netz im Modus Rapid",
         "Wählen Sie die Feinheit über die Voreinstellung oder tippen Sie die Voxelzahl frei ein; die Schätzung nennt Zeit und Grafikspeicher.",
         _alle("res_preset_combo", "voxel_count_edit", "voxel_estimate_label"), _alle("res_preset_combo", "voxel_count_edit"), "schnell"),
        ("netz_voxelize", "Voxelnetz erzeugen",
         "„Voxelnetz generieren“ erzeugt das Rapid-Netz und blendet das CAD-Modell aus. „Gitter ausrichten“ legt das Gitter an schräge Bauteile.",
         _alle("voxelize_btn", "grid_btn"), _alle("voxelize_btn"), "schnell"),
        ("netz_exact", "Netz im Modus Exact",
         "Im Modus Exact entsteht ein Tetraedernetz: „Einstellungen“ für die Feinheit, „Vernetzen“ erzeugt es, „Netz anzeigen“ zeigt es. "
         "Fragt das Programm nach dem Referenzlauf, ist „Ja“ (erst Rapid) genauer.",
         _alle("praezise_einst_btn", "praezise_vorschau_btn", "praezise_netz_btn"), _alle("praezise_vorschau_btn"), "praezise"),
        ("netz_exact_erweitert", "Netz erweitert (Exact)",
         "„Erweitert“ öffnet die erweiterten Netzeinstellungen: größte und kleinste Elementgröße, mehr Elemente an Rundungen und Kontakten, "
         "Verfeinerung an gewählten Flächen. Leer heißt: wie die Grundfeinheit.",
         _alle("praezise_erweitert_btn"), _alle("praezise_erweitert_btn"), "praezise"),
    ],
    [   # 5 Rechnen
        ("rechnen", "5 · Rechnen",
         "Jetzt wird gerechnet. Vorher prüft das Programm das Modell und meldet Fehler wie fehlende Lager mit Abhilfe.",
         _reiter_knopf(4), _reiter_knopf(4), "schnell"),
        ("rechnen_knopf", "Der grüne Rechnen-Knopf",
         "„Rechnen“ (F5) startet alle Lastfälle, der Pfeil daneben nur einen; der Knopf steht auch oben rechts. "
         "Fragt das Programm nach Zwischenschritten, lässt sich mit „Ja“ der Ablauf später abspielen.",
         _alle("solve_band_btn"), _alle("solve_band_btn"), "schnell"),
        ("rechnen_topologie", "Topologie",
         "„Topologie“ sucht bei vorgegebenem Volumen die steifste Form im Bauraum (nur im Modus Rapid).",
         _alle("topo_btn"), _alle("topo_btn"), "schnell"),
    ],
    [   # 6 Ergebnisse
        ("ergebnisse", "6 · Ergebnisse",
         "Hier werten Sie die Rechnung aus. Der Reiter erscheint mit Inhalt, sobald ein Ergebnis vorliegt.",
         _reiter_knopf(5), _reiter_knopf(5), "schnell"),
        ("ergebnisse_art", "Ergebnis wählen",
         "Unter „Ergebnis“ wählen Sie Gruppe und Größe, etwa Verschiebung oder Spannung. "
         "Die Gruppe „Lagerreaktionen“ zeigt Kräfte und Momente an den Lagern als Fenster im Bild. "
         "Mit Kontakt gibt es auch die Gruppe „Kontakt“ (Druck, Spalt, Reibspannung).",
         _ergebnisart, _ergebnisart, "schnell"),
        ("ergebnisse_minmax", "Min / Max",
         "„Min / Max“ setzt Fähnchen an die Extremwerte. Ein Maximum an einer scharfen Kante ist nicht belastbar.",
         _alle("minmax_btn"), _alle("minmax_btn"), "schnell"),
        ("ergebnisse_ablesen", "Werte ablesen",
         "„Punkt-Inspektor“ liest den Wert an einer Stelle, „Pfad“ entlang einer Linie.",
         _alle("point_inspector_btn", "path_btn"), _alle("point_inspector_btn"), "schnell"),
        ("ergebnisse_schnitt", "Schnitt",
         "„Schnitt“ blickt ins Innere des Bauteils.",
         _alle("clip_action_btn"), _alle("clip_action_btn"), "schnell"),
        ("ergebnisse_deckkraft", "Deckkraft",
         "„Deckkraft“ (rechts im Band, in jedem Reiter) öffnet drei Regler: für CAD-Modell, Voxelnetz und Ergebnis. Damit blenden Sie ein "
         "Teil aus oder sehen durch das Bauteil hindurch.",
         _alle("view_btn"), _alle("view_btn"), "schnell"),
        ("ergebnisse_varianten", "Varianten",
         "„Variante speichern“ legt die Rechnung im Projekt ab, „Vergleichen“ stellt Varianten nebeneinander.",
         _alle("snapshot_btn", "compare_btn"), _alle("snapshot_btn"), "schnell"),
    ],
    [   # 7 Bericht
        ("bericht", "7 · Bericht",
         "Hier halten Sie das Ergebnis fest.",
         _reiter_knopf(6), _reiter_knopf(6), "schnell"),
        ("bericht_pdf", "Rechenbericht",
         "„Bericht (PDF)“ erzeugt den Rechenbericht mit Modell, Randbedingungen und Ergebnissen. „Bericht anpassen“ wählt die Abschnitte. „Messwerte (Excel)“ gibt Messpunkte und Messlinien als Tabelle aus.",
         _alle("report_btn", "report_edit_btn"), _alle("report_btn"), "schnell"),
        ("bericht_pptx", "Bericht als PowerPoint",
         "„Bericht (PowerPoint)“ erstellt dieselben Inhalte als Folien zum Weiterbearbeiten. "
         "Eigenes Logo und eigene Farben stellen Sie unter Einstellungen bei „PowerPoint-Vorlage“ ein.",
         _alle("pptx_btn"), _alle("pptx_btn"), "schnell"),
        ("bericht_daten", "Daten exportieren",
         "„Ergebnis (VTU)“ exportiert alle Felder für ParaView, „Knotenwerte (CSV)“ eine Tabelle, „Modell (STEP)“ das Modell oder die "
         "optimierte Form als CAD-Datei oder STL.",
         _alle("export_vtu_btn", "export_csv_btn", "export_step_btn"), _alle("export_vtu_btn"), "schnell"),
    ],
]


_OHNE_RAPID = False                             # gesetzt beim Aufbau einer Führung (siehe Fuehrung.__init__)


def rapid_gesperrt(win):
    """True, wenn die Systemprüfung Rapid sperrt (zum Beispiel keine NVIDIA-Grafikkarte): die Einführung läuft dann im Modus Exact."""
    sp = getattr(win, "_systempruefung", None)
    return bool(sp is not None and getattr(sp, "gesperrt_schnell", ""))


def _m(modus):
    """Modus, in dem ein Schild gezeigt wird: ohne Rapid (keine NVIDIA-Karte) immer Exact."""
    return "praezise" if _OHNE_RAPID and modus == "schnell" else modus


def _setze_reiter(k, modus="schnell"):
    """Reiter k zeigen; Modus nur wechseln, wenn er nicht schon passt (die Schilder nennen den Modus ausdrücklich)."""
    def f(c):
        w = c.win
        ziel_modus = _m(modus)
        if ziel_modus and getattr(w, "modus", ziel_modus) != ziel_modus:
            w.set_modus(ziel_modus)
        w.set_reiter(k)
    return f


def schritte_reiter():
    out = []
    for k, schilder in enumerate(REITER_SCHILDER):
        for key, titel, text, ziele, haupt, modus in schilder:
            if _OHNE_RAPID and key in NUR_RAPID:
                continue
            out.append(Schritt(f"reiter_{key}", titel, text, ziele=ziele, haupt=haupt, vorher=_setze_reiter(k, modus), teil="reiter"))
    return out


def _modus(m, reiter=3):
    def f(c):
        c.win.set_reiter(reiter)
        c.win.set_modus(_m(m))
    return f


def _modus_gruppen(c):
    w = c.win
    return [g for g, _l, tabs, m in w.ribbon._groups
            if tabs is not None and 3 in tabs and (m is None or m == w.modus) and g.isVisibleTo(w)]


def schritte_modus():
    return [
        Schritt("modus_vergleich", "Zwei Rechenarten: Rapid und Exact",
                "Rapid rechnet Voxel auf der GPU: Sekunden bis Minuten, ideal für Entwürfe und Vergleiche. Exact rechnet auf einem "
                "Tetraedernetz: genauer an Kerben, dazu Plastizität und große Verformungen. Beide können Kontakt.",
                ziele=_alle("modus_widget"), haupt=_alle("modus_schnell_btn", "modus_praezise_btn"),
                vorher=_modus("schnell"), teil="modus"),
        Schritt("modus_wechsel", "Der Moduswechsel",
                "Jetzt steht Exact (violett). Alle Eingaben gelten unverändert, das Ergebnis des anderen Modus bleibt erhalten. "
                "Im Reiter „Netz & Modus“ erscheint die Gruppe „Exact-Netz“.",
                ziele=lambda c: _alle("modus_widget")(c) + _modus_gruppen(c), haupt=_alle("modus_praezise_btn"),
                vorher=_modus("praezise"), teil="modus"),
        Schritt("modus_grenzen", "Zurück zu Rapid – und die Grenzen",
                "Rapid braucht eine NVIDIA-Grafikkarte, ihr Speicher begrenzt die Voxelzahl. Exact braucht Arbeitsspeicher und Zeit, "
                "besonders bei Reibung und Gummi. Faustregel: erst Rapid, dann die kritische Stelle mit Exact nachrechnen.",
                ziele=lambda c: _alle("modus_widget")(c) + _modus_gruppen(c), haupt=_alle("modus_schnell_btn"),
                vorher=_modus("schnell"), teil="modus"),
    ]


# ------------------------------------------------------------------------------------------------ Vergleichsfenster
def _tmp(c, name):
    """Arbeitsordner der Führung (wird am Ende gelöscht)."""
    if c.arbeitsordner is None:
        c.arbeitsordner = tempfile.mkdtemp(prefix="fem_einfuehrung_")
    p = os.path.join(c.arbeitsordner, name)
    os.makedirs(p, exist_ok=True)
    return p


def beispiel_daten():
    """Inhalt von beispiele/kragbalken/beispiel.json (None, wenn es fehlt)."""
    try:
        with open(BEISPIEL_DATEN, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def beispiel_variante():
    """Ordner der gespeicherten Variante des Beispiels (ergebnis.npz) oder None."""
    ordner = os.path.join(BEISPIEL_ORDNER, "varianten")
    if os.path.isdir(ordner):
        for n in sorted(os.listdir(ordner)):
            if os.path.exists(os.path.join(ordner, n, "ergebnis.npz")):
                return os.path.join(ordner, n)
    return None


def vergleichsfenster(c):
    """Vergleichsfenster (`CompareWindow`) auf einer Kopie der Beispielvariante – der Beispielordner bleibt unverändert."""
    from src.postprocessing.compare_window import CompareWindow

    def bauen():
        ordner = _tmp(c, "varianten")
        v = beispiel_variante()
        if v is not None:
            ziel = os.path.join(ordner, os.path.basename(v))
            if not os.path.exists(ziel):
                shutil.copytree(v, ziel)
            geo = os.path.join(BEISPIEL_ORDNER, "varianten", "_geometrie")
            if os.path.isdir(geo) and not os.path.exists(os.path.join(ordner, "_geometrie")):
                shutil.copytree(geo, os.path.join(ordner, "_geometrie"))
        w = c.win
        cw = CompareWindow(ordner, w, load_setup_callback=None, style_sheet=w.styleSheet(),
                           bg_white=getattr(w, "_bg_is_white", False))
        cw.show()
        for i in range(cw.list.count()):                       # die erste gespeicherte Rechnung anhaken
            it = cw.list.item(i)
            if it.flags() & Qt.ItemIsUserCheckable and it.data(Qt.UserRole) is not None:
                it.setCheckState(Qt.Checked)
                break
        return cw
    return c.eigenes("vergleich", bauen)


def _vf(*namen):
    return lambda c: [getattr(vergleichsfenster(c), n) for n in namen]


def schritte_vergleich():
    return [
        Schritt("vergleich_aufruf", "Vergleichsfenster: wo aufrufen?",
                "Das Vergleichsfenster öffnen Sie im Reiter „Ergebnisse“ mit „Vergleichen“. Es stellt gespeicherte Varianten Ihres Projekts "
                "nebeneinander.",
                ziele=_alle("compare_btn"), haupt=_alle("compare_btn"), vorher=_setze_reiter(5), teil="vergleich"),
        Schritt("vergleich_liste", "Vergleichsfenster: gespeicherte Rechnungen",
                     "Das Vergleichsfenster stellt gespeicherte Rechnungen nebeneinander. Haken Sie bis zu vier an; „Variante als "
                     "Projekt laden“ holt eine ins Hauptfenster zurück.",
                     ziele=_vf("list"), haupt=_vf("list"), fenster=vergleichsfenster, teil="vergleich"),
        Schritt("vergleich_art", "Ergebnisart und Farbskala",
                     "Hier wählen Sie die Größe, etwa Spannung oder Verschiebung. „Gemeinsame Farbskala“ legt für alle Ansichten "
                     "dieselben Grenzen fest, „Manuelle Skala“ gibt sie selbst vor.",
                     ziele=_vf("field_combo", "common_clim", "manual_clim"), haupt=_vf("field_combo"),
                fenster=vergleichsfenster, teil="vergleich"),
        Schritt("vergleich_diff", "Differenzbild",
                     "„Differenzbild“ zeigt zweite minus erste Rechnung: blau kleiner, rot größer. So sehen Sie, ob eine Änderung "
                     "die Spannung an der richtigen Stelle senkt.",
                     ziele=_vf("diff_cb"), haupt=_vf("diff_cb"), fenster=vergleichsfenster, teil="vergleich"),
        Schritt("vergleich_pfad", "Pfad, Min / Max und Schnitt",
                     "„Pfad“ zeichnet den Verlauf einer Größe entlang einer Linie für alle Rechnungen. „Min / Max“ setzt Fähnchen, "
                     "„Schnitt“ blickt ins Innere.",
                     ziele=_vf("path_btn", "path_mode_combo", "minmax_btn", "clip_action_btn", "clip_edit_btn"),
                haupt=_vf("path_btn"), fenster=vergleichsfenster, teil="vergleich"),
        Schritt("vergleich_schnell_praezise", "Rapid ↔ Exact: Abweichungstabelle, Sonde, Pfad",
                     "Haben Sie dasselbe Modell mit Rapid und Exact gerechnet, vergleicht „Rapid ↔ Exact“ beide: als Bild, "
                     "Differenz, Abweichungstabelle, Sonde und Pfad.",
                     ziele=_alle("praezise_vergleich_btn"), haupt=_alle("praezise_vergleich_btn"),
                vorher=lambda c: (c.win.set_reiter(5), c.win.set_modus("praezise")), teil="vergleich"),
    ]


# ------------------------------------------------------------------------------------------------ CAD-Fenster
def beispiel_modell():
    """STEP-Datei des Beispiels (Kragbalken) für die CAD-Führung; None, wenn sie fehlt."""
    for n in sorted(os.listdir(BEISPIEL_ORDNER)) if os.path.isdir(BEISPIEL_ORDNER) else []:
        if n.endswith(("_model.stp", "_model.step")):
            return os.path.join(BEISPIEL_ORDNER, n)
    return None


def stl_fenster(c):
    """Fenster „Netz importieren“ mit einer STL-Datei, die aus dem Beispielbalken erzeugt wird."""
    from src.stl_import_dialog import StlImportDialog

    def bauen():
        from build123d import export_stl, import_step
        pfad = beispiel_modell()
        stl = os.path.join(_tmp(c, "stl"), "Beispielbalken.stl")
        export_stl(import_step(pfad), stl)
        dlg = StlImportDialog(stl, c.win)
        dlg.show()
        QApplication.processEvents()
        dlg.laden()
        QApplication.processEvents()
        return dlg
    return c.eigenes("stl", bauen)


def geometrie_fenster(c):
    """Fenster „Geometrie anpassen“ am Beispielbalken."""
    from src.geometry.importer import load_step_parts
    from src.geometry_edit_dialog import GeometryEditDialog

    def bauen():
        w = c.win
        parts = w.cad_parts or load_step_parts(beispiel_modell())
        dlg = GeometryEditDialog(parts, [], parent=w, style_sheet=w.styleSheet(),
                                 bg_white=getattr(w, "_bg_is_white", False))
        dlg.show()
        QApplication.processEvents()
        return dlg
    return c.eigenes("geometrie", bauen)


def _sf(*namen):
    return lambda c: [getattr(stl_fenster(c), n) for n in namen]


def _gf(*namen):
    return lambda c: [getattr(geometrie_fenster(c), n) for n in namen]


def schritte_cad():
    s = []
    s.append(Schritt("cad_stl_aufruf", "STL-Import: wo aufrufen?",
                     "Das STL-Fenster öffnen Sie im Reiter „Geometrie“ mit „CAD importieren“: Wählen Sie dort eine STL- oder OBJ-Datei, "
                     "dann erscheint das Fenster.",
                     ziele=_alle("import_btn"), haupt=_alle("import_btn"), vorher=_setze_reiter(0), teil="cad"))
    s.append(Schritt("cad_stl_start", "STL-Import: wozu?",
                     "Eine STL-Datei besteht nur aus Dreiecken. Dieses Fenster erkennt darin Ebenen, Zylinder und Kugeln, färbt sie "
                     "und baut daraus einen Körper. Hier ist ein Balken in STL umgewandelt.",
                     ziele=_sf("plotter"), haupt=_sf("plotter"), fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_stl_erkennung", "Erkennung einstellen",
                     "„Automatisch“ misst das Rauschen selbst, einen festen Wert in mm geben Sie nur bei Bedarf vor. Der Winkel "
                     "trennt Flächen an Kanten, „Neu erkennen“ startet mit den geänderten Werten.",
                     ziele=_sf("tol_auto", "tol_wert", "tol_spin", "winkel_spin", "verrauscht", "neu_btn"),
                     haupt=_sf("neu_btn"), fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_stl_gebiete", "Erkannte Gebiete",
                     "Die Tabelle listet alle erkannten Gebiete. Ein Klick auf eine Zeile hebt das Gebiet im Bild hervor, die "
                     "Meldung darunter nennt Auffälliges.",
                     ziele=_sf("tabelle", "je_gebiet", "info"), haupt=_sf("tabelle"), fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_stl_zusammen", "Gebiete zusammenfügen",
                     "Zerfällt eine Fläche in mehrere Gebiete, markieren Sie diese und klicken „Zusammenfügen“. „Automatisch "
                     "zusammenfügen“ erledigt alle sicheren Fälle auf einmal.",
                     ziele=_sf("zusammen_btn", "rest_btn", "zurueck_btn", "auto_btn"), haupt=_sf("zusammen_btn"),
                     fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_stl_vorschlaege", "Vorschläge zum Zusammenfügen",
                     "Das Programm schlägt vor, welche Gebiete zusammengehören, mit einer Güte von 0 bis 1. Sie übernehmen einzelne "
                     "Vorschläge oder alle bis zu einer Güte.",
                     ziele=_sf("vorschlag_tab", "v_ueber_btn", "v_ablehnen_btn", "v_bis_spin", "v_bis_btn"),
                     haupt=_sf("vorschlag_tab"), fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_stl_ende", "Übernehmen oder Abbrechen",
                     "„Übernehmen“ baut einen STEP-Körper und lädt ihn ins Hauptfenster, „Abbrechen“ lässt alles, wie es war.",
                     ziele=_sf("ok_btn", "abbruch_btn"), haupt=_sf("ok_btn"), fenster=stl_fenster, teil="cad"))
    s.append(Schritt("cad_geo_aufruf", "Geometrie anpassen: wo aufrufen?",
                     "Das Fenster öffnen Sie im Reiter „Geometrie“ mit „Geometrie anpassen“. Es braucht ein geladenes Modell.",
                     ziele=_alle("geo_edit_btn"), haupt=_alle("geo_edit_btn"), vorher=_setze_reiter(0), teil="cad"))
    s.append(Schritt("cad_geo_start", "Geometrie anpassen: wozu?",
                     "Hier ändern Sie das Modell, ohne zurück ins CAD zu müssen: Wände aufdicken, Bohrungen verschieben, Kanten "
                     "runden. Werkzeug wählen, Flächen markieren, Vorschau prüfen.",
                     ziele=_gf("tool_combo", "plotter"), haupt=_gf("tool_combo"), fenster=geometrie_fenster, teil="cad"))
    s.append(Schritt("cad_geo_auswahl", "Flächen wählen",
                     "Gewählt wird im Bild mit der rechten Maustaste, mit Strg mehrere. Die linke Taste dreht die Ansicht, die Zeile "
                     "darunter nennt die Auswahl.",
                     ziele=_gf("sel_label", "btn_clear"), haupt=_gf("sel_label"), fenster=geometrie_fenster, teil="cad"))
    s.append(Schritt("cad_geo_ausfuehren", "Vorschau, Ausführen, Rückgängig",
                     "„Vorschau“ zeigt die Änderung, ohne sie festzuhalten. „Ausführen“ übernimmt sie, „Letzte Änderung rückgängig“ "
                     "nimmt sie zurück.",
                     ziele=_gf("btn_preview", "btn_run", "btn_undo", "bc_label"), haupt=_gf("btn_preview"),
                     fenster=geometrie_fenster, teil="cad"))
    s.append(Schritt("cad_geo_ende", "Übernehmen oder Abbrechen",
                     "„Übernehmen“ gibt die Geometrie ans Hauptfenster, Voxelnetz und Ergebnisse werden dort verworfen. „Abbrechen“ "
                     "schließt ohne Folgen.",
                     ziele=_gf("btn_ok"), haupt=_gf("btn_ok"), fenster=geometrie_fenster, teil="cad"))
    return s


# ------------------------------------------------------------------------------------------------ Beispiel
def beispiel_laden(c, quelle=None, projekt="Kragbalken.json"):
    """Beispielprojekt laden (fragt vorher, wenn das aktuelle Projekt Änderungen hat). quelle: Ordner des Beispiels
    (Standard Kragbalken), projekt: Name der Projektdatei darin."""
    quelle = quelle or BEISPIEL_ORDNER
    w = c.win
    if w.cad_parts and w.isWindowModified():
        r = QMessageBox.question(w, "Beispiel laden", "Das Beispiel ersetzt das aktuelle Projekt. Ungespeicherte Änderungen "
                                 "gehen verloren.\n\nFortfahren?")
        if r != QMessageBox.Yes:
            raise AbbruchSchritt()
    # Das Beispiel wird vor dem Laden in einen Arbeitsordner kopiert: Speichern oder Rechnen verändert nie die Vorlage.
    ziel = _tmp(c, "beispiel_" + os.path.basename(quelle))
    c.beispiel_kopie = ziel
    for n in os.listdir(quelle):
        q = os.path.join(quelle, n)
        if os.path.isfile(q):
            shutil.copy2(q, ziel)
    if os.path.isdir(os.path.join(quelle, "varianten")):                 # gespeicherte Ergebnisse (TM7: Rapid und Exact)
        shutil.copytree(os.path.join(quelle, "varianten"), os.path.join(ziel, "varianten"), dirs_exist_ok=True)
    w._restoring_autosave = True                # die Arbeitskopie gehört nicht in „zuletzt geöffnet“
    try:
        w.load_project_file(os.path.join(ziel, projekt))
    finally:
        w._restoring_autosave = False
    w.project_file = None                       # kein Speichern in den Arbeitsordner; „Speichern unter“ fragt nach dem Ziel
    w.setWindowModified(False)


class AbbruchSchritt(Exception):
    """Ein Schritt kann nicht gezeigt werden (zum Beispiel Nutzer lehnt das Laden ab): Führung endet."""


def _bc_texte(w):
    return "; ".join(str(b.get("display") or b.get("subtype") or "") for b in w.bcs if b.get("type") != "temperature")


def _wert(d, name):
    for e in (d or {}).get("erwartet", []):
        if e.get("name") == name:
            return e
    return {}


def _zahl(x, stellen=3):
    return f"{x:.{stellen}f}".replace(".", ",")


def schritte_beispiel():
    d = beispiel_daten() or {}
    erw = d.get("erwartet", [])
    zeilen = "\n".join(f"• {e['name']}: Soll {_zahl(e['soll'], e.get('stellen', 3))} {e['einheit']}"
                       + (f", gerechnet {_zahl(e['ist'], e.get('stellen', 3))}" if "ist" in e else "")
                       for e in erw)
    return [
        Schritt("beispiel_start", "Beispiel: Kragbalken",
                "Ein Stahlbalken (200 × 20 × 20 mm), links fest eingespannt, am freien Ende 1000 N nach unten: der Validierungsfall T02 mit "
                "Sollwerten aus der Balkentheorie. Gerechnet wird nichts neu; die Ergebnisse stammen aus der gespeicherten Rechnung.",
                vorher=lambda c: (c.win.set_modus("schnell"), beispiel_laden(c), c.win.set_reiter(0)), teil="beispiel"),
        Schritt("beispiel_geometrie", "Beispiel · 1 Geometrie",
                "Das Modell ist geladen: ein Bauteil, 200 mm lang, Querschnitt 20 × 20 mm. Ein Klick im Modellbaum zeigt die Maße; "
                "im eigenen Projekt laden Sie hier Ihre Datei mit „CAD importieren“.",
                ziele=_reiter_ziele(0), haupt=_alle("import_btn"), vorher=_setze_reiter(0), teil="beispiel"),
        Schritt("beispiel_werkstoff", "Beispiel · 2 Werkstoffe & Kontakte", "",
                ziele=_reiter_ziele(1), haupt=_alle("material_btn"), vorher=_setze_reiter(1), teil="beispiel"),
        Schritt("beispiel_lasten", "Beispiel · 3 Lasten & Lager", "",
                ziele=_reiter_ziele(2), haupt=_alle("support_btn", "force_btn"), vorher=_setze_reiter(2), teil="beispiel"),
        Schritt("beispiel_netz", "Beispiel · 4 Netz & Modus", "",
                ziele=_reiter_ziele(3), haupt=_alle("voxelize_btn"), vorher=_setze_reiter(3), teil="beispiel"),
        Schritt("beispiel_rechnen", "Beispiel · 5 Rechnen",
                "Im eigenen Projekt drücken Sie jetzt „Rechnen“ (F5). Hier wird nichts gerechnet"
                + (f"; die gespeicherte Rechnung dauerte {_zahl(d['rechenzeit_s'], 1)} s." if d.get("rechenzeit_s") else "."),
                ziele=_reiter_ziele(4), haupt=_alle("solve_btn"), vorher=_setze_reiter(4), teil="beispiel"),
        Schritt("beispiel_ergebnisse", "Beispiel · 6 Ergebnisse",
                "Die gespeicherte Rechnung (rot = Spannung am höchsten) stimmt mit der Balkentheorie überein:\n\n" + zeilen,
                ziele=_vf("list", "field_combo"), haupt=_vf("field_combo"), fenster=vergleichsfenster, teil="beispiel"),
        Schritt("beispiel_ablesen", "Beispiel · Werte ablesen",
                "Im eigenen Projekt sehen Sie dieses Bild im Reiter „Ergebnisse“. Die Werte lesen Sie mit „Punkt-Inspektor“ und „Pfad“ ab.",
                ziele=_alle("point_inspector_btn", "path_btn"), haupt=_alle("point_inspector_btn"), vorher=_setze_reiter(5), teil="beispiel"),
        Schritt("beispiel_ende", "Beispiel · Ihr Einstieg",
                "Probieren Sie es selbst: Kraft im Reiter „Lasten & Lager“ ändern, „Rechnen“ (F5) und im Reiter „Ergebnisse“ die Werte "
                "gegen die Formel prüfen. Das Beispiel liegt unter beispiele/kragbalken/.",
                vorher=lambda c: c.win.set_reiter(0), teil="beispiel"),
    ]


# ------------------------------------------------------------------------------------------------ Temperatur (TM7)
def kk_daten():
    """Inhalt von beispiele/kuehlkoerper/beispiel.json (None, wenn es fehlt)."""
    try:
        with open(os.path.join(KK_ORDNER, "beispiel.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _kk_laden(c):
    """Beispiel „Kühlkörper mit Leistungsbaustein“ laden (Arbeitskopie); Rapid, weil die Wärmerechnung dort Sekunden dauert."""
    c.win.set_modus(_m("schnell"))
    if not _kk_geladen(c):
        beispiel_laden(c, KK_ORDNER, KK_PROJEKT)
    c.win.set_reiter(0)


def _kk_geladen(c):
    return len(c.win.cad_parts) == 2 and any(b.get("type") == "thermal" for b in c.win.bcs)


def _kk_vergleich(c):
    """Vergleichsfenster auf einer Kopie der gespeicherten Ergebnisse (Rapid und Exact) des Kühlkörper-Beispiels."""
    from src.postprocessing.compare_window import CompareWindow

    def bauen():
        ordner = _tmp(c, "varianten_kk")
        quelle = os.path.join(KK_ORDNER, "varianten")
        if os.path.isdir(quelle):
            shutil.copytree(quelle, ordner, dirs_exist_ok=True)
        w = c.win
        cw = CompareWindow(ordner, w, load_setup_callback=None, style_sheet=w.styleSheet(),
                           bg_white=getattr(w, "_bg_is_white", False))
        cw.show()
        for i in range(cw.list.count()):                       # beide gespeicherten Rechnungen anhaken
            it = cw.list.item(i)
            if it.flags() & Qt.ItemIsUserCheckable and it.data(Qt.UserRole) is not None:
                it.setCheckState(Qt.Checked)
        return cw
    return c.eigenes("vergleich_kk", bauen)


def sh_daten():
    """Inhalt von beispiele/schnapphaken/beispiel.json (None, wenn es fehlt)."""
    try:
        with open(os.path.join(SH_ORDNER, "beispiel.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _sh_laden(c):
    """Beispiel „Schnapphaken“ laden (Arbeitskopie); die gespeicherten Rechnungen stehen unter den Varianten."""
    c.win.set_modus(_m("schnell"))
    if not _sh_geladen(c):
        beispiel_laden(c, SH_ORDNER, SH_PROJEKT)
    c.win.set_reiter(0)
    _sh_kamera(c)


def _sh_kamera(c):
    """UB3 (N194): Blick schräg von vorn (−Y) und oben auf den Haken – die Nase des Hakens liegt am Balkenende und ist von der Seite
    (Blick in +Y) im Profil zu sehen; die Standardansicht verdeckte sie."""
    try:
        pl = c.win.plotter
        pl.view_vector((0.45, -1.0, 0.55), viewup=(0.0, 0.0, 1.0))
        pl.reset_camera()
        pl.camera.zoom(1.5)
        pl.render()
    except Exception:                                            # noqa: BLE001 – nur Ansicht
        pass


def _sh_reiter(n):
    """Reiter n einstellen und die Blickrichtung auf den Haken setzen (UB3, N194)."""
    reiter = _setze_reiter(n)

    def _f(c):
        reiter(c)
        _sh_kamera(c)
    return _f


def _sh_geladen(c):
    return len(c.win.cad_parts) == 2 and any(k.get("type") == "frictional" and abs(float(k.get("mu", 0) or 0) - 0.2) < 1e-9 for k in (c.win.contacts or []))


def schritte_schnapphaken():
    """Kurzer Teil „Kontakt mit Reibung“ am Beispiel Schnapphaken (Doku 53 § 5b, BS1/RW1). Die Führung rechnet nie."""
    d = sh_daten() or {}
    ist = {str(e.get("name", "")): e.get("ist") for e in d.get("erwartet", [])}
    mu_ist = next((v for k, v in ist.items() if k.startswith("Reibkraft / Normalkraft")), None)
    return [
        Schritt("sh_start", "Kontakt mit Reibung: Beispiel Schnapphaken",
                "Ein Schnapphaken aus Kunststoff wird über ein Stahlstück gedrückt und biegt sich dabei auf. Das Beispiel zeigt, "
                "wie das Programm Kontakt mit Reibung rechnet. Gerechnet wird hier nichts; die Ergebnisse sind gespeichert.",
                vorher=_sh_laden, teil="schnapphaken"),
        Schritt("sh_kontakt", "Kontakt mit Reibung · Kontakt",
                "Zwischen Haken und Stahlstück liegt ein Kontakt mit Reibung, Reibwert μ = 0,2. Das Kontaktfenster legt fest, "
                "ob die Teile gleiten, haften oder abheben dürfen.",
                ziele=_alle("contact_btn", "contact_detect_btn"), haupt=_alle("contact_btn"), vorher=_sh_reiter(1), teil="schnapphaken"),
        Schritt("sh_last", "Kontakt mit Reibung · Last",
                "Die Wurzel des Hakens ist fest gelagert. Das Stahlstück wird um 3 Millimeter verschoben, also ist ein Weg vorgegeben "
                "und keine Kraft. Die Kraft an der Wurzel ergibt sich aus der Rechnung. Bei 5 Millimetern rastet er ein.",
                ziele=_dock, haupt=_dock, vorher=_sh_reiter(2), teil="schnapphaken"),
        Schritt("sh_rechnen", "Kontakt mit Reibung · Rechnen",
                "Rapid rechnet das Beispiel in etwa einer halben Minute, Exact (Netz, CalculiX) in einigen Minuten. "
                "Beide stehen in den gespeicherten Varianten. Rechnen Sie selbst mit „Rechnen“ (F5).",
                ziele=_reiter_ziele(4), haupt=_alle("solve_btn"), vorher=_sh_reiter(4), teil="schnapphaken"),
        Schritt("sh_ergebnis", "Kontakt mit Reibung · Kontaktdruck und Reibkraft",
                "Im Reiter „Ergebnisse“ zeigt „Kontaktdruck“, wo der Haken aufliegt. Die Ergebnisliste nennt unter „Kontakt“ die Normalkraft "
                "(Summe) und die Reibkraft."
                + (f" Reibkraft geteilt durch Normalkraft ergibt hier {_zahl(mu_ist, 3)}, also den Reibwert μ = 0,2." if mu_ist else ""),
                ziele=_ergebnisart, haupt=_ergebnisart, vorher=_sh_reiter(5), teil="schnapphaken"),
        Schritt("sh_ende", "Kontakt mit Reibung · Ihr Einstieg",
                "Probieren Sie es selbst: Reibwert ändern und neu rechnen. Reibkraft geteilt durch Normalkraft folgt dem Reibwert. "
                "Das Beispiel liegt unter beispiele/schnapphaken/.",
                vorher=lambda c: (c.win.set_reiter(0), _sh_kamera(c)), teil="schnapphaken"),
    ]


def schritte_temperatur():
    """Kurzer Teil „Temperatur“ am Beispiel Kühlkörper mit Leistungsbaustein (Doku 60, TM7, WG1). Die Führung rechnet nie."""
    d = kk_daten() or {}
    return [
        Schritt("temp_start", "Temperatur: Beispiel Kühlkörper",
                "Ein Leistungsbaustein mit 10 W Verlustleistung sitzt unter einem Aluminium-Kühlkörper. Das Programm berechnet, wie heiß es wird "
                "und welche Spannung die Wärmedehnung macht. Gerechnet wird hier nichts; die Ergebnisse sind gespeichert.",
                vorher=_kk_laden, teil="temperatur"),
        Schritt("temp_werkstoff", "Temperatur · Werkstoff",
                "Für die Wärme braucht jeder Werkstoff die Wärmeleitfähigkeit λ in W/(m·K). Alu leitet gut (190), Kupfer noch besser (390), Kunststoff schlecht (0,2). "
                "Fehlt λ, meldet die Prüfliste das.",
                ziele=_reiter_ziele(1), haupt=_alle("material_btn"), vorher=_setze_reiter(1), teil="temperatur"),
        Schritt("temp_waerme", "Temperatur · Wärme auf Flächen",
                "Im Reiter „Lasten & Lager“ gibt es in der Gruppe „Wärme“ den Knopf „Wärme definieren“: ein Fenster für alle Wärme-Eingaben. "
                "„Wirkt auf“ wählt die Fläche (Temperatur halten, Konvektion, Heizleistung, Wärmestrom, Strahlung) oder das ganze Bauteil "
                "(Wärmequelle, Temperaturänderung ΔT). Farben im Bild: Wärmeflächen violett, Lager grün, Lasten rot, die angeklickte Fläche "
                "orange; die Legende steht unten links. Hier gibt Konvektion (h = 10, Luft 23 °C) die Wärme an die "
                "Umgebung ab. Flächen ohne eigene Wärmeangabe geben von sich aus Wärme an Luft ab (Knopf „Umgebung (Luft)“, Eintrag im Modellbaum).",
                ziele=lambda c: list(c.win.waerme_btns), haupt=lambda c: list(c.win.waerme_btns),
                vorher=_setze_reiter(2), teil="temperatur"),
        Schritt("temp_quelle", "Temperatur · Wärmequelle",
                "Die 10 W entstehen im Baustein: Klicken Sie im Modellbaum auf das Bauteil, im Eigenschaftsfeld steht „Wärmequelle im Bauteil (W)“ (oder im Fenster „Wärme definieren“ unter „Ganzes Bauteil“). "
                "Eine Senke gibt man negativ ein.",
                ziele=_dock, haupt=_dock, vorher=_setze_reiter(2), teil="temperatur"),
        Schritt("temp_kontakt", "Temperatur · Wärme zwischen Bauteilen",
                "Zwischen Baustein und Kühlkörper liegt Wärmeleitpaste. Der Kontakt „Ohne Abheben“ drückt den Baustein an und leitet die "
                "Wärme mit h_c = 20 000 W/(m²·K). Was jede Kontaktart mechanisch und thermisch macht, steht im Kontaktfenster.",
                ziele=_alle("contact_btn", "contact_detect_btn"), haupt=_alle("contact_btn"), vorher=_setze_reiter(1), teil="temperatur"),
        Schritt("temp_rechnen", "Temperatur · Rechnen in Rapid oder Exact",
                "Gerechnet wird wie immer mit „Rechnen“ (F5), in Rapid oder Exact. Die Wärme kommt zuerst, danach die Spannung aus der Wärmedehnung. "
                "Beide Modi liefern dieselben Größen.",
                ziele=_reiter_ziele(4), haupt=_alle("solve_btn"), vorher=_setze_reiter(4), teil="temperatur"),
        Schritt("temp_ergebnis", "Temperatur · Ergebnisse",
                "Unter „Ergebnis“ stehen Temperatur, Temperaturänderung, Wärmestromdichte und Gefälle. In der Ergebnisliste zeigt die Wärmebilanz, "
                "dass zugeführte und abgeführte Leistung gleich sind (10 W)."
                + (f" Höchste Temperatur: {_zahl(d['t_max'], 1)} °C." if d.get("t_max") else ""),
                ziele=_ergebnisart, haupt=_ergebnisart, vorher=_setze_reiter(5), teil="temperatur"),
        Schritt("temp_vergleich", "Temperatur · Rapid und Exact vergleichen",
                "Hier stehen beide gespeicherten Rechnungen nebeneinander, Rapid und Exact. Wählen Sie „Temperatur (°C)“: Die Bilder stimmen "
                "bis auf wenige Grad überein.",
                ziele=lambda c: [_kk_vergleich(c).list, _kk_vergleich(c).field_combo], haupt=lambda c: [_kk_vergleich(c).field_combo],
                fenster=_kk_vergleich, teil="temperatur"),
        Schritt("temp_ende", "Temperatur · Ihr Einstieg",
                "Probieren Sie es selbst: Konvektion ändern, Strahlung ergänzen, „Rechnen“. Die Werkstoffgrenze meldet das Programm von selbst, "
                "wenn ein Bauteil zu heiß wird. Das Beispiel liegt unter beispiele/kuehlkoerper/.",
                vorher=lambda c: c.win.set_reiter(0), teil="temperatur"),
    ]


def _beispiel_texte(c, s):
    """Texte, die vom geladenen Projekt abhängen (stehen so immer im Einklang mit dem, was im Fenster zu sehen ist)."""
    w = c.win
    if s.kennung == "beispiel_werkstoff":
        m = w.material or {}
        return (f"Werkstoff Stahl: E = {m.get('E', '?'):g} MPa, ν = {m.get('nu', '?'):g}, Dichte {m.get('rho', '?'):g} t/m³. "
                "Kontakte gibt es nicht, das Modell hat nur ein Bauteil. „Werkstoff wählen“ ändert den Werkstoff.")
    if s.kennung == "beispiel_lasten":
        return (f"Im Modellbaum stehen: {_bc_texte(w)}. Das Lager hält die linke Stirnfläche fest, die Kraft greift rechts an. "
                "Es gibt einen Lastfall. Im Bild ist das Lager grün, die Kraft rot mit Pfeil; gelb zeigt die Fläche, die Sie im Modellbaum anklicken "
                "(Wärmeflächen wären orange).")
    if s.kennung == "beispiel_netz":
        n = getattr(w, "pitch", None)
        return (("Das Voxelnetz ist erzeugt" if "voxel" in getattr(w, "actors", {}) else "Das Netz entsteht beim Rechnen")
                + (f": ein Würfel misst {_zahl(n, 2)} mm, der Balken ist {_zahl(20 / n, 0)} Voxel dick" if n else "")
                + ". Die Durchbiegung weicht um etwa 0,7 % von der Formel ab. Modus: „Rapid“.")
    return s.text


# ------------------------------------------------------------------------------------------------ Bedienung und Arbeitsweise
def _bedienung_vorher(c):
    """Schritt „Bedienung“: erst den Kragbalken laden, damit die 3D-Ansicht etwas zeigt (EW1, T01)."""
    w = c.win
    if getattr(w, "modus", "schnell") != _m("schnell"):
        w.set_modus(_m("schnell"))
    if not w.cad_parts:                          # ein schon geladenes Projekt bleibt unverändert (nichts wird ersetzt)
        beispiel_laden(c)
    w.set_reiter(0)


def schritte_bedienung(teil="erststart"):
    """Schilder „Bedienung auf einen Blick“ am geladenen Kragbalken (vorher: ein Schild an der Startseite)."""
    return [
        Schritt("bedienung", "Die 3D-Ansicht",
                "Hier liegt Ihr Modell, hier ein Kragbalken. Linke Taste ziehen dreht, mittlere Taste verschiebt, das Mausrad zoomt, "
                "Linksklick wählt eine Fläche.",
                ziele=_ansicht, haupt=_ansicht, vorher=_bedienung_vorher, teil=teil,
                tipp="Rückgängig (Pfeile oben links) gilt für Randbedingungen, Kontakte, Werkstoffe, Lastfälle und Bauteile; "
                     "der Pfeil am Knopf zeigt den Verlauf."),
        Schritt("bedienung_reiter", "Reiter und Rechnen",
                "Die Reiter wechseln Sie per Klick oder mit den Pfeiltasten. Gerechnet wird mit dem grünen Knopf „Rechnen“ oder F5, aus jedem Reiter.",
                ziele=lambda c: [c.win.step_bar, c.win.solve_btn], haupt=_alle("solve_btn"), vorher=_setze_reiter(0), teil=teil,
                tipp="Fahren Sie mit der Maus über einen Knopf: Der Tooltip nennt Zweck und Bedienung."),
        Schritt("bedienung_modus", "Rapid und Exact",
                "Oben rechts wählen Sie die Rechenart. Rapid rechnet Voxel auf der Grafikkarte: Sekunden bis Minuten, ideal für Entwürfe. "
                "Exact rechnet auf einem Tetraedernetz: genauer an Kerben, mit Plastizität und großen Verformungen.",
                ziele=_alle("modus_widget"), haupt=_alle("modus_schnell_btn", "modus_praezise_btn"), vorher=_setze_reiter(0), teil=teil,
                tipp="Im Modus Exact sind Akzentlinie oben und Statusleiste unten violett, im Modus Rapid blau."),
        Schritt("bedienung_statusleiste", "Die Statusleiste",
                "Unten meldet die Statusleiste (blau in Rapid, violett in Exact), was das Programm tut: „gespeichert“, Rechenzeit, "
                "Warnungen, Grafikspeicher. Schauen Sie dort nach, wenn scheinbar nichts passiert.",
                ziele=lambda c: [c.win.statusBar()], haupt=lambda c: [c.win.statusBar()], vorher=_setze_reiter(0), teil=teil,
                tipp="Rechts in der Statusleiste stehen die aktiven Einheiten (Voreinstellung mm, N, MPa)."),
    ]


def schritt_bedienung():                          # Rückwärtsverträglichkeit (erster Schritt)
    return schritte_bedienung("arbeitsweise")[0]


def schritte_arbeitsweise():
    # EW2: jedes Schild höchstens 40 Wörter und 3 Sätze (vorher bis zu 90 Wörter); lange Seiten sind auf mehrere Schilder verteilt
    return [
        *schritte_bedienung("arbeitsweise"),
        Schritt("arb_grob_fein", "Vorgehen: von grob nach fein",
                "Rechnen Sie zuerst grob (0,1 bis 0,3 Mio. Voxel): Das dauert Sekunden und zeigt, ob Lager, Lasten und Werkstoffe plausibel sind. "
                "Erst danach verfeinern Sie.",
                ziele=_alle("res_preset_combo", "voxel_count_edit", "voxel_estimate_label", "voxelize_btn"),
                haupt=_alle("voxelize_btn"), vorher=_setze_reiter(3), teil="arbeitsweise",
                tipp="Prüfen Sie nach dem Netz im Bild, ob Radien, Bohrungen und dünne Wände ankommen, bevor Sie rechnen."),
        Schritt("arb_netz_schaetzung", "Schätzung und dünne Wände",
                "Die Schätzung neben der Voxelzahl nennt vorab Rechenzeit und Grafikspeicher. Über die Wanddicke sollten mindestens 3 Voxel liegen; "
                "sonst nennt die Statuszeile den Anteil dünner Wände.",
                ziele=_alle("voxel_estimate_label", "voxel_count_edit"), haupt=_alle("voxel_estimate_label"),
                vorher=_setze_reiter(3), teil="arbeitsweise",
                tipp="Ist die Schätzung zu groß, wählen Sie eine gröbere Voreinstellung und verfeinern erst später."),
        Schritt("arb_modell", "Modell aufbauen: Radien",
                "Modellieren Sie Kerben mit Radius: Eine scharfe Innenkante hat theoretisch unendliche Spannung, der Wert wächst mit jeder "
                "Verfeinerung. Ein Radius braucht mindestens 3 bis 4 Voxel.",
                ziele=_reiter_ziele(0), haupt=_alle("geo_edit_btn"), vorher=_setze_reiter(0), teil="arbeitsweise",
                tipp="Mit „Geometrie anpassen“ runden Sie scharfe Kanten, ohne zurück ins CAD zu müssen."),
        Schritt("arb_lasten", "Lasten und Lager",
                "Verteilen Sie Lasten auf Flächen von mindestens 4 Voxelflächen und halten Sie Abstand zwischen Lager, Lasteinleitung und der "
                "Stelle, die Sie bewerten. In Baugruppen braucht jedes Bauteil ein Lager oder einen Kontakt.",
                ziele=_reiter_ziele(2), haupt=_alle("support_btn", "force_btn"), vorher=_setze_reiter(2), teil="arbeitsweise",
                tipp="Für Schraubverbindungen gilt: erst Anziehen, dann Betriebslast; die Lastschritte legen das fest."),
        Schritt("arb_warnungen", "Warnungen lesen, bevor Sie einen Wert verwenden",
                "Der Auswertungsbaum nennt unter „Hinweise zum Ergebnis“, wo ein Wert nicht belastbar ist: an scharfen Innenkanten, Lagerrändern "
                "und unter Punktlasten. Ein Klick auf den Eintrag zeigt die Stelle.",
                ziele=lambda c: _reiter_ziele(5)(c), haupt=_erstes_sichtbares("minmax_btn"), vorher=_setze_reiter(5),
                teil="arbeitsweise",
                tipp="Lesen Sie die Hinweise, bevor Sie einen Maximalwert in einen Bericht übernehmen."),
        Schritt("arb_warnungen_grenzen", "Streckgrenze und große Verformung",
                "Auch eine überschrittene Streckgrenze und eine Verschiebung über 5 % der Bauteilgröße meldet das Programm: Die lineare Rechnung "
                "gilt dort nicht.",
                ziele=lambda c: _reiter_ziele(5)(c), haupt=_erstes_sichtbares("minmax_btn"), vorher=_setze_reiter(5),
                teil="arbeitsweise",
                tipp="Dann wechseln Sie auf den Modus Exact: Plastizität und große Verformungen rechnet nur er."),
        Schritt("arb_konvergenz", "Ist das Netz fein genug?",
                "Die „Konvergenzstudie“ rechnet dieselbe Aufgabe mit 2 bis 3 Auflösungen und zeigt, ob ein Wert stabil ist oder mit jeder "
                "Verfeinerung nur wächst (Singularität).",
                ziele=_alle("konvergenz_btn"), haupt=_alle("konvergenz_btn"), vorher=_setze_reiter(5), teil="arbeitsweise",
                tipp="Machen Sie die Studie für die Größe, auf die es ankommt, nicht nur für das globale Maximum."),
        Schritt("arb_submodell", "Kleine Kerben: Submodell",
                "Kleine Kerben auf großen Bauteilen rechnen Sie mit „Submodell“ nach: Nur ein Kasten um die Kerbe wird fein gerechnet, die "
                "Verschiebungen der Gesamtrechnung gelten am Rand.",
                ziele=_alle("submodel_btn"), haupt=_alle("submodel_btn"), vorher=_setze_reiter(5), teil="arbeitsweise",
                tipp="Das Submodell lohnt sich, wenn die Kerbe viel kleiner ist als das Bauteil."),
        Schritt("arb_praezise", "Kritische Stelle mit Exact nachrechnen",
                "Bei Zweifeln, bei Kontakt mit Reibung, Plastizität, großen Verformungen oder Gummi wechseln Sie auf „Exact“: Alle Eingaben "
                "gelten weiter, „Verfeinern aus Rapid“ legt das Netz dort fein an, wo Rapid hohe Spannungen zeigt.",
                ziele=lambda c: _alle("modus_widget")(c) + _modus_gruppen(c), haupt=_alle("modus_praezise_btn"),
                vorher=_modus("praezise"), teil="arbeitsweise",
                tipp="Rechnen Sie zuerst im Modus Rapid: Das Ergebnis bleibt beim Wechsel erhalten und dient als Plausibilitätsprüfung."),
        Schritt("arb_vergleich_re", "Rapid und Exact gegenüberstellen",
                "„Rapid ↔ Exact“ stellt beide Rechnungen an denselben Stellen gegenüber: Passen sie zusammen, ist Rapid bestätigt; sonst ist "
                "Exact an Kerben und im Kontakt genauer.",
                ziele=_alle("praezise_vergleich_btn"), haupt=_alle("praezise_vergleich_btn"),
                vorher=lambda c: (c.win.set_modus("praezise"), c.win.set_reiter(5)), teil="arbeitsweise",
                tipp="Beide Rechnungen müssen zum selben Modell und denselben Lasten gehören."),
        Schritt("arb_dokumentieren", "Nachvollziehbar arbeiten",
                "Speichern Sie nach jeder wichtigen Rechnung eine Variante und vergleichen Sie im Vergleichsfenster, statt Werte im Kopf zu "
                "behalten. Der Bericht (PDF oder PowerPoint) hält fest, womit gerechnet wurde.",
                ziele=_alle("snapshot_btn", "compare_btn", "units_label"), haupt=_alle("snapshot_btn"),
                vorher=lambda c: (c.win.set_modus(_m("schnell")), c.win.set_reiter(5)), teil="arbeitsweise",
                tipp="Geben Sie Varianten einen sprechenden Namen („Rippe 3 mm“); die Einheiten stehen unten in der Statuszeile."),
    ]


# ------------------------------------------------------------------------------------------------ Mitmach-Führung (EW1)
# Der Nutzer führt die Schritte am Kragbalken selbst aus; „Weiter“ wird frei, sobald das Programm den Erfolg erkennt (Programmzustand).
def _mitmach_start(c):
    """Kragbalken laden (ein schon geladenes Projekt bleibt) und in den Modus bringen, in dem gearbeitet wird."""
    _bedienung_vorher(c)


def _zustand_aendert(fkt):
    """Merker/Bedingung-Paar: wahr, sobald sich `fkt(w)` gegenüber dem Stand beim Zeigen des Schritts geändert hat."""
    return (lambda c: fkt(c.win)), (lambda c, merk: fkt(c.win) != merk)


def _material_zustand(w):
    return repr(getattr(w, "material", None))


def _bc_zustand(w):
    return (repr(getattr(w, "bcs", None)), bool(w.gravity_checkbox.isChecked()))


def _ergebnis_zustand(w):
    return (id(getattr(w, "computed_results", None)), id(getattr(w, "praezise_ergebnis", None)))


def _klick_merker(name):
    """Merker/Bedingung-Paar: wahr, nachdem der Knopf `name` geklickt wurde (für Schritte ohne eindeutige Zustandsänderung)."""
    def merke(c):
        flag = {"ok": False}
        knopf = getattr(c.win, name, None)
        if knopf is not None:
            def slot(*_):
                flag["ok"] = True
            knopf.clicked.connect(slot)
            c._aufraeumen.append(lambda: _loesen(knopf, slot))
        return flag
    return merke, (lambda c, merk: bool(merk and merk["ok"]))


def _loesen(knopf, slot):
    try:
        knopf.clicked.disconnect(slot)
    except (RuntimeError, TypeError):
        pass


def _fenster_auf_zu(klasse):
    """Bedingung: ein Fenster der Klasse wurde geöffnet und wieder geschlossen."""
    def sichtbar():
        return any(type(x).__name__ == klasse and x.isVisible() for x in QApplication.topLevelWidgets())

    def merke(c):
        return {"gesehen": sichtbar()}

    def bedingung(c, merk):
        if sichtbar():
            merk["gesehen"] = True
            return False
        return bool(merk.get("gesehen"))
    return merke, bedingung


def _netz_ziele(c):
    w = c.win
    return _alle("voxelize_btn" if getattr(w, "modus", "schnell") == "schnell" else "praezise_vorschau_btn")(c)


def _netz_merker():
    a, b = _klick_merker("voxelize_btn")
    a2, b2 = _klick_merker("praezise_vorschau_btn")
    return (lambda c: (a(c), a2(c))), (lambda c, merk: b(c, merk[0]) or b2(c, merk[1]))


def _mitmach_schritte():
    mw, bw = _zustand_aendert(_material_zustand)
    mb, bb = _zustand_aendert(_bc_zustand)
    mn, bn = _netz_merker()
    mr, br = _zustand_aendert(_ergebnis_zustand)
    mg, bg = _fenster_auf_zu("GeometryEditDialog")
    ms, bs = _fenster_auf_zu("StlImportDialog")
    mv, bv = _fenster_auf_zu("CompareWindow")
    mk, bk = _klick_merker("contact_detect_btn")
    stl = os.path.normpath(STL_UEBUNG)
    var = os.path.normpath(os.path.join(BEISPIEL_ORDNER, "varianten"))
    reiter = lambda k: (lambda c: c.win.set_reiter(k))                      # noqa: E731
    t = "mitmachen"
    return {
        "1": [
            Schritt("mitmachen_start", "Mitmachen: Kragbalken",
                    "Sie bearbeiten jetzt selbst einen Kragbalken (200 × 20 × 20 mm, Stahl). Bei jedem Schritt führen Sie die Aufgabe aus; "
                    "„Weiter“ wird frei, sobald sie erledigt ist. „Überspringen“ geht immer.",
                    vorher=lambda c: (_mitmach_start(c), c.win.set_reiter(0)), teil=t),
            Schritt("mitmachen_werkstoff", "Werkstoff ändern",
                    "Der Balken hat Stahl. Ein anderer Werkstoff ändert die Steifigkeit und damit die Durchbiegung.",
                    ziele=_alle("material_btn"), haupt=_alle("material_btn"), vorher=reiter(1), teil=t,
                    aufgabe="Klicken Sie auf „Werkstoff wählen“ und wählen Sie einen anderen Werkstoff, etwa Aluminium.",
                    merke=mw, bedingung=bw),
            Schritt("mitmachen_schwerkraft", "Eine Last anlegen",
                    "Lasten legen Sie im Reiter „Lasten & Lager“ an. „Schwerkraft“ geht ohne Flächenwahl und zeigt den Ablauf.",
                    ziele=_alle("gravity_btn"), haupt=_alle("gravity_btn"), vorher=reiter(2), teil=t,
                    aufgabe="Klicken Sie auf „Schwerkraft“: Der Eintrag erscheint im Modellbaum rechts.",
                    merke=mb, bedingung=bb),
            Schritt("mitmachen_last_aendern", "Die Last im Modellbaum ändern",
                    "Jede Last steht im Modellbaum. Ein Klick darauf öffnet sie zum Ändern.",
                    ziele=_dock, haupt=_dock, vorher=reiter(2), teil=t,
                    aufgabe="Wählen Sie im Modellbaum die Kraft am Balkenende und ändern Sie ihren Wert, zum Beispiel auf 500 N.",
                    merke=mb, bedingung=bb),
            Schritt("mitmachen_kontakt", "Kontakte erkennen",
                    "Bei Baugruppen finden Sie hier berührende Bauteile. Der Kragbalken ist ein Bauteil: Das Programm meldet das, "
                    "so sehen Sie, wo der Knopf liegt.",
                    ziele=_alle("contact_detect_btn"), haupt=_alle("contact_detect_btn"), vorher=reiter(1), teil=t,
                    aufgabe="Klicken Sie auf „Kontakte erkennen“ und bestätigen Sie die Meldung mit „OK“.",
                    merke=mk, bedingung=bk),
        ],
        "2": [
            Schritt("mitmachen_netz", "Das Netz erzeugen",
                    "Ohne Netz keine Rechnung. Im Modus Rapid entsteht ein Voxelnetz, im Modus Exact ein Tetraedernetz.",
                    ziele=_netz_ziele, haupt=_netz_ziele, vorher=lambda c: (_mitmach_start(c), c.win.set_reiter(3)), teil=t,
                    aufgabe="Klicken Sie auf „Voxelnetz generieren“ (im Modus Exact auf „Vernetzen“).",
                    merke=mn, bedingung=bn),
            Schritt("mitmachen_rechnen", "Rechnen",
                    "Der Kragbalken ist in Sekunden gerechnet. Danach wechselt das Programm selbst zu den Ergebnissen.",
                    ziele=_alle("solve_band_btn"), haupt=_alle("solve_band_btn"), vorher=reiter(4), teil=t,
                    aufgabe="Klicken Sie auf „Rechnen“ (F5) und warten Sie, bis die Rechnung fertig ist.",
                    merke=mr, bedingung=br),
        ],
        "3": [
            Schritt("mitmachen_ergebnisse", "Ergebnisse ansehen",
                    "Im Reiter „Ergebnisse“ stehen die Größen der Rechnung. Die Durchbiegung am Balkenende ist die Verschiebung nach unten.",
                    ziele=_ergebnisart, haupt=_ergebnisart, vorher=lambda c: (_mitmach_start(c), c.win.set_reiter(4)), teil=t,
                    aufgabe="Wechseln Sie in den Reiter „Ergebnisse“ (Klick oben oder Pfeiltaste) und wählen Sie die Verschiebung.",
                    merke=lambda c: None, bedingung=lambda c, m: c.win._reiter == 5),
            Schritt("mitmachen_geometrie", "Geometrie anpassen",
                    "Hier ändern Sie Bohrungen, Rundungen und Wandstärken, ohne zurück ins CAD zu müssen.",
                    ziele=_alle("geo_edit_btn"), haupt=_alle("geo_edit_btn"), vorher=reiter(0), teil=t,
                    aufgabe="Öffnen Sie „Geometrie anpassen“, sehen Sie sich das Fenster an und schließen Sie es mit „Abbrechen (nichts ändern)“.",
                    merke=mg, bedingung=bg),
            Schritt("mitmachen_vergleich", "Varianten vergleichen",
                    "Gespeicherte Rechnungen eines Projekts stellt das Vergleichsfenster nebeneinander. Das Beispiel ist nicht gespeichert, "
                    "deshalb fragt das Programm nach dem Variantenordner.",
                    ziele=_alle("compare_btn"), haupt=_alle("compare_btn"), vorher=reiter(5), teil=t,
                    aufgabe="Klicken Sie auf „Vergleichen“, wählen Sie den Ordner " + var + " und schließen Sie das Fenster wieder.",
                    merke=mv, bedingung=bv),
            *([Schritt("mitmachen_stl", "STL-Import",
                       "Eine STL-Datei besteht nur aus Dreiecken. „CAD importieren“ öffnet dafür ein Fenster, das Ebenen und Zylinder erkennt. "
                       "Die Übungsdatei ist eine Platte mit Loch.",
                       ziele=_alle("import_btn"), haupt=_alle("import_btn"), vorher=reiter(0), teil=t,
                       aufgabe="Klicken Sie auf „CAD importieren“, wählen Sie die Datei " + stl + ", sehen Sie sich das Fenster an "
                               "und schließen Sie es mit „Abbrechen“ (der Balken bleibt unverändert).",
                       merke=ms, bedingung=bs)] if os.path.isfile(stl) else []),
            Schritt("mitmachen_bericht", "Bericht",
                    "„Bericht (PDF)“ hält Modell, Randbedingungen und Ergebnisse fest, „Bericht (PowerPoint)“ dasselbe als Folien. "
                    "Das probieren Sie später am eigenen Projekt.",
                    ziele=_alle("report_btn", "pptx_btn"), haupt=_alle("report_btn"), vorher=reiter(6), teil=t, aufgabe="Öffnen Sie den Reiter „Bericht“.",
                    merke=lambda c: None, bedingung=lambda c, m: c.win._reiter == 6),
            Schritt("mitmachen_ende", "Geschafft",
                    "Sie haben Werkstoff, Last, Netz, Rechnung, Ergebnisse und Geometrie selbst bedient. "
                    + ("Kontakte, Vergleich und STL-Import" if os.path.isfile(stl) else "Kontakte und Vergleich")
                    + " kennen Sie jetzt vom Mitmachen.",         # HT1: ohne Beispiel-STL entfällt der STL-Schritt
                    vorher=reiter(0), teil=t),
        ],
    }


def schritte_mitmachen(teil="alle"):
    d = _mitmach_schritte()
    if teil == "alle":
        return d["1"] + d["2"] + d["3"]
    return d[teil]


# ------------------------------------------------------------------------------------------------ Aufbau der Teile
def schritt_ohne_rapid():
    return Schritt("ohne_rapid", "Keine NVIDIA-Grafikkarte: Modus Exact",
                   "Die Systemprüfung hat keine nutzbare NVIDIA-Grafikkarte gefunden. Rapid rechnet auf dieser Karte und ist daher "
                   "gesperrt. Die Einführung läuft stattdessen im Modus Exact; Bedienung, Reiter und Ergebnisse bleiben gleich.",
                   ziele=_alle("modus_widget"), haupt=_alle("modus_praezise_btn"), vorher=_modus("praezise", 0), teil="erststart")


def schritte_willkommen():
    return [Schritt("willkommen", "Willkommen",
                    "Diese Einführung zeigt die Bedienung an einem Beispiel: die sieben Reiter, die Rechenarten Rapid und Exact und die "
                    "Fenster für STL-Import, Geometrie und Vergleich. „Weiter“ geht voran, „Beenden“ bricht ab.",
                    vorher=_setze_reiter(0), teil="erststart")]


def schritte_schluss():
    return [Schritt("schluss", "Das war der Überblick",
                    "Unter Hilfe → Einführung anzeigen wiederholen Sie jeden Teil einzeln, auch das Beispiel Kragbalken und die "
                    "Arbeitsweise. Zu jedem Knopf nennt der Tooltip Zweck und Bedienung.",
                    vorher=_modus("schnell", 0), teil="erststart")]


BAUER = {
    "erststart": lambda: (schritte_willkommen() + ([schritt_ohne_rapid()] if _OHNE_RAPID else []) + schritte_bedienung() + schritte_reiter() + schritte_modus() + schritte_cad()
                          + schritte_vergleich() + schritte_schluss()),
    "reiter": schritte_reiter,
    "modus": schritte_modus,
    "vergleich": schritte_vergleich,
    "cad": schritte_cad,
    "beispiel": schritte_beispiel,
    "temperatur": schritte_temperatur,
    "schnapphaken": schritte_schnapphaken,
    "arbeitsweise": schritte_arbeitsweise,
    "mitmachen": lambda: schritte_mitmachen("alle"),
    "mitmachen_1": lambda: schritte_mitmachen("1"),
    "mitmachen_2": lambda: schritte_mitmachen("2"),
    "mitmachen_3": lambda: schritte_mitmachen("3"),
}


def alle_schritte():
    """Alle verschiedenen Schritte (Erststart, Reiter und Modus teilen sich ihre)."""
    out, gesehen = [], set()
    for teil, _ in TEILE:
        for s in BAUER[teil]():
            if s.kennung not in gesehen:
                gesehen.add(s.kennung)
                out.append(s)
    return out


# ------------------------------------------------------------------------------------------------ Overlay
class Overlay(QWidget):
    """Durchscheinendes Fenster über `fenster`: abgedunkelt bis auf die Ziele, dazu die Karte mit dem Text."""
    weiter = Signal()
    zurueck = Signal()
    abbruch = Signal()
    ueberspringen = Signal()

    def __init__(self, fenster):
        super().__init__(fenster, Qt.Tool | Qt.FramelessWindowHint)
        self.fenster = fenster
        self.setObjectName("TutorialOverlay")
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.StrongFocus)
        self._ziele, self._haupt = [], []
        self._grenze = 0
        self._mitmach = False                   # Mitmach-Schritt: nicht abgedunkelt, Klicks außerhalb von Karte und Rahmen gehen durch
        self.karte = QFrame(self)
        self.karte.setObjectName("TutorialKarte")
        self.karte.setStyleSheet(
            "#TutorialKarte{background:#ffffff;border:2px solid #4da3ff;border-radius:10px;}"
            "#TutorialKarte QLabel{color:#1c1c1c;background:transparent;}"
            "#TutorialKarte QPushButton{background:#eef3fa;color:#1c1c1c;border:1px solid #9fb3cc;border-radius:5px;padding:5px 14px;}"
            "#TutorialKarte QPushButton:hover{background:#dde8f5;}"
            "#TutorialKarte QPushButton:disabled{color:#9a9a9a;}"
            "#TutorialKarte QLabel#TutorialAufgabe{background:#e6f2ff;border:1px solid #9cc6f0;border-radius:6px;padding:6px 8px;color:#10304f;}"
            "#TutorialKarte QLabel#TutorialErledigt{color:#1a7f37;font-weight:bold;}"
            "#TutorialKarte QLabel#TutorialTipp{background:#fff6dd;border:1px solid #f0cf7a;border-radius:6px;padding:6px 8px;color:#3a2f00;}"
            "#TutorialKarte QPushButton#TutorialWeiter{background:#2f7fe0;color:#ffffff;border:1px solid #2468b8;font-weight:bold;}")
        v = QVBoxLayout(self.karte)
        v.setContentsMargins(16, 12, 16, 12)
        v.setSpacing(8)
        self.kopf = QLabel()
        self.kopf.setStyleSheet("color:#6b7a8c;font-size:11px;")
        self.titel = QLabel()
        f = QFont(self.titel.font())
        f.setPointSize(f.pointSize() + 3)
        f.setBold(True)
        self.titel.setFont(f)
        self.titel.setWordWrap(True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.PlainText)
        self.text.setMinimumWidth(380)
        self.text.setMaximumWidth(460)
        self.tipp = QLabel()
        self.tipp.setObjectName("TutorialTipp")
        self.tipp.setWordWrap(True)
        self.tipp.setTextFormat(Qt.PlainText)
        self.tipp.setMaximumWidth(460)
        v.addWidget(self.kopf)
        v.addWidget(self.titel)
        v.addWidget(self.text)
        v.addWidget(self.tipp)
        self.aufgabe = QLabel()
        self.aufgabe.setObjectName("TutorialAufgabe")
        self.aufgabe.setWordWrap(True)
        self.aufgabe.setTextFormat(Qt.PlainText)
        self.aufgabe.setMaximumWidth(460)
        self.erledigt = QLabel("✓ Erledigt – weiter mit „Weiter“")
        self.erledigt.setObjectName("TutorialErledigt")
        v.addWidget(self.aufgabe)
        v.addWidget(self.erledigt)
        h = QHBoxLayout()
        self.beenden_btn = QPushButton("Beenden")
        self.zurueck_btn = QPushButton("Zurück")
        self.weiter_btn = QPushButton("Weiter")
        self.ueberspringen_btn = QPushButton("Überspringen")
        self.weiter_btn.setObjectName("TutorialWeiter")
        self.weiter_btn.setDefault(True)
        h.addWidget(self.beenden_btn)
        h.addStretch(1)
        h.addWidget(self.zurueck_btn)
        h.addWidget(self.ueberspringen_btn)
        h.addWidget(self.weiter_btn)
        v.addLayout(h)
        self.beenden_btn.clicked.connect(self.abbruch)
        self.zurueck_btn.clicked.connect(self.zurueck)
        self.weiter_btn.clicked.connect(self.weiter)
        self.ueberspringen_btn.clicked.connect(self.ueberspringen)
        self.aufgabe.hide()
        self.erledigt.hide()
        self.ueberspringen_btn.hide()
        fenster.installEventFilter(self)
        self._anpassen()

    # -- Lage
    def _anpassen(self):
        f = self.fenster
        self.setGeometry(QRect(f.mapToGlobal(QPoint(0, 0)), f.size()))
        self._karte_setzen()                    # EW2: auch ohne Ziele (Willkommen) unter der Leiste bzw. mittig
        self._maske()
        self.update()

    def eventFilter(self, obj, ev):
        if obj is self.fenster:
            t = ev.type()
            if t in (QEvent.Move, QEvent.Resize):
                QTimer.singleShot(0, self._anpassen)
            elif t in (QEvent.Hide, QEvent.WindowStateChange) and not self.fenster.isVisible():
                self.hide()
            elif t == QEvent.Show and self.isHidden():
                self.show()
                self._anpassen()
        return False

    # -- Inhalt
    def setze(self, titel, text, kopf, ziele, haupt, erster, letzter, tipp="", aufgabe="", grenze=0):
        self._ziele, self._haupt = ziele, haupt
        self._grenze = int(grenze)             # EW2: die Karte steht ganz unter dieser Höhe (Unterkante der Leiste bzw. der Reiter)
        self._mitmach = bool(aufgabe)
        self.aufgabe.setText("Aufgabe: " + aufgabe if aufgabe else "")
        self.aufgabe.setVisible(bool(aufgabe))
        self.erledigt.hide()
        self.ueberspringen_btn.setVisible(bool(aufgabe))
        self.weiter_btn.setEnabled(not aufgabe)
        self.kopf.setText(kopf)
        self.titel.setText(titel)
        self.text.setText(text)
        self.tipp.setText("Tipp: " + tipp if tipp else "")
        self.tipp.setVisible(bool(tipp))
        self.zurueck_btn.setEnabled(not erster)
        self.weiter_btn.setText("Fertig" if letzter else "Weiter")
        self.karte.adjustSize()
        self._anpassen()
        if not aufgabe:
            self.weiter_btn.setFocus()

    def setze_erledigt(self):
        """Mitmach-Schritt erledigt: „Weiter“ wird frei."""
        self.erledigt.show()
        self.weiter_btn.setEnabled(True)
        self.karte.adjustSize()
        self._anpassen()

    def _maske(self):
        """Mitmach-Schritt: das Fenster fängt nur noch Karte und einen schmalen Ring um die Ziele ab; alles andere bedient das Programm."""
        if not self._mitmach:
            self.clearMask()
            return
        reg = QRegion(self.karte.geometry())
        for r in self._ziele + self._haupt:
            gross = r.adjusted(-7, -7, 7, 7)
            reg = reg.united(QRegion(gross).subtracted(QRegion(r.adjusted(-1, -1, 1, 1))))
        self.setMask(reg)

    def _karte_setzen(self):
        self.karte.layout().activate()
        self.karte.adjustSize()
        cw, ch = self.karte.width(), self.karte.height()
        B, H = self.width(), self.height()
        rects = self._ziele + [r for r in self._haupt if r not in self._ziele]
        gr = self._grenze
        if not rects:
            self.karte.move(max(0, (B - cw) // 2), max(gr + 14 if gr else 0, (H - ch) // 3))
            return
        rand = 14
        kand = [QPoint((B - cw) // 2, (H - ch) // 2)]
        if gr:                                  # EW2: Lagen direkt unter der Leiste (Mitte, links, rechts, mittig zu jedem Ziel)
            kand += [QPoint((B - cw) // 2, gr + rand), QPoint(rand, gr + rand), QPoint(B - cw - rand, gr + rand)]
            kand += [QPoint(min(max(rand, r.center().x() - cw // 2), max(rand, B - cw - rand)), gr + rand) for r in rects]
        for r in rects:
            cx = min(max(rand, r.center().x() - cw // 2), max(rand, B - cw - rand))
            cy = min(max(rand, r.center().y() - ch // 2), max(rand, H - ch - rand))
            kand += [QPoint(cx, r.bottom() + rand), QPoint(cx, r.top() - ch - rand),
                     QPoint(r.right() + rand, cy), QPoint(r.left() - cw - rand, cy)]
        kand += [QPoint(rand, rand), QPoint(B - cw - rand, rand), QPoint(rand, H - ch - rand), QPoint(B - cw - rand, H - ch - rand)]
        erstes = rects[0]
        bestes, wert = None, None
        for p in kand:
            k = QRect(p, QSize(cw, ch))
            if k.left() < 0 or k.top() < 0 or k.right() > B or k.bottom() > H or k.top() < gr:
                continue
            ueber = sum(_flaeche(k.intersected(r)) for r in rects)
            abst = (k.center() - erstes.center()).manhattanLength()
            s = (ueber, abst)
            if wert is None or s < wert:
                bestes, wert = p, s
        self.karte.move(bestes if bestes is not None else QPoint(rand, max(rand, gr + rand)))

    # -- Zeichnen
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        voll = QPainterPath()
        voll.addRect(self.rect())
        loch = QPainterPath()
        for r in self._ziele + self._haupt:               # vereinigen: überlappende Rechtecke dürfen sich nicht aufheben
            einzeln = QPainterPath()
            einzeln.addRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)
            loch = loch.united(einzeln)
        if not self._mitmach:
            p.fillPath(voll.subtracted(loch), ABDUNKELN)
            p.fillPath(loch.intersected(voll), FANG)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(RAHMEN, 2))
        for r in self._ziele:
            p.drawRoundedRect(r.adjusted(-3, -3, 3, 3), 6, 6)
        p.setPen(QPen(HAUPT, 3))
        for r in self._haupt:
            p.drawRoundedRect(r.adjusted(-4, -4, 4, 4), 7, 7)
        p.end()

    # -- Eingaben: alles abfangen, bedient wird über die Karte und die Tasten
    def mousePressEvent(self, e):
        e.accept()

    mouseReleaseEvent = mouseDoubleClickEvent = mouseMoveEvent = wheelEvent = mousePressEvent

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space, Qt.Key_PageDown):
            if self.weiter_btn.isEnabled():
                self.weiter.emit()
        elif k in (Qt.Key_Left, Qt.Key_Backspace, Qt.Key_PageUp):
            self.zurueck.emit()
        elif k == Qt.Key_Escape:
            self.abbruch.emit()
        else:
            e.accept()

    def closeEvent(self, e):
        try:
            self.fenster.removeEventFilter(self)
        except RuntimeError:
            pass
        super().closeEvent(e)


def _flaeche(r):
    return 0 if r.isEmpty() else r.width() * r.height()


def _in_sicht(z):
    """TN1: Liegt das Ziel in einem Rollbereich außerhalb des sichtbaren Ausschnitts (Fenster zu niedrig, z. B. der Schritt
    „Pfad, Min / Max und Schnitt“ im Vergleichsfenster), rollt der Bereich das Ziel in die Sicht – sonst hellt die Einführung eine
    Stelle unterhalb des Fensters auf und das Ziel bleibt dunkel."""
    from PySide6.QtWidgets import QScrollArea
    p = z.parentWidget()
    while p is not None:
        if isinstance(p, QScrollArea):
            p.ensureWidgetVisible(z, 0, 12)
            QApplication.processEvents()
            return
        p = p.parentWidget()


def _rechtecke(fenster, ziele):
    """Ziele (Widgets oder QRect) als Rechtecke in Koordinaten von `fenster`; unsichtbare und fremde Widgets entfallen."""
    for z in reversed(list(ziele)):                  # das erste Ziel zuletzt: es bleibt sichtbar, wenn nicht alle Platz haben
        if z is not None and not isinstance(z, QRect) and z.isVisibleTo(fenster):
            _in_sicht(z)
    out = []
    for z in ziele:
        if isinstance(z, QRect):
            out.append(z)
            continue
        if z is None or not z.isVisibleTo(fenster) or z.window() is not fenster.window() and z.window() is not fenster:
            continue
        r = QRect(z.mapTo(fenster, QPoint(0, 0)), z.size())
        if not r.isEmpty():
            out.append(r)
    return out


# ------------------------------------------------------------------------------------------------ Ablauf
class Fuehrung(QObject):
    """Ablauf eines Teils der Einführung."""
    beendet = Signal(str)                       # „fertig“ oder „abgebrochen“
    geaendert = Signal(int)

    def __init__(self, win, teil):
        super().__init__(win)
        self.win, self.teil = win, teil
        global _OHNE_RAPID
        _OHNE_RAPID = rapid_gesperrt(win)
        self.schritte = BAUER[teil]()
        self.index = -1
        self.overlay = None
        self.fenster = win
        self.arbeitsordner = None
        self.beispiel_kopie = None              # Arbeitskopie des geladenen Beispiels (bleibt nach der Führung, N50)
        self._eigene = {}
        self._zustand = None
        self.ergebnis = None                    # nach dem Ende „fertig“ oder „abgebrochen“
        self.fehler = None
        self.merk = None                        # Ausgangszustand des Mitmach-Schritts
        self.erledigt = True                    # Mitmach-Schritt erledigt (oder kein Mitmach-Schritt)
        self._abfrage = QTimer(self)
        self._abfrage.setInterval(250)
        self._abfrage.timeout.connect(self._pruefe)
        self._aufraeumen = []                   # Funktionen, die Verbindungen des Mitmach-Schritts lösen

    # -- Hilfen für die Schritte
    def eigenes(self, schluessel, bauen):
        """Zusatzfenster der Führung (einmal gebaut, bis die Führung zum Hauptfenster zurückkehrt oder endet)."""
        w = self._eigene.get(schluessel)
        if w is None or not w.isVisible():
            w = self._eigene[schluessel] = bauen()
        return w

    def _eigene_schliessen(self, ausser=None):
        for k, w in list(self._eigene.items()):
            if w is ausser:
                continue
            self._eigene.pop(k)
            try:
                # NICHT w.deleteLater(): Wird ein Vergleichsfenster samt eigener 3D-Ansicht (VTK) zerstört, ist die 3D-Ansicht
                # des Hauptfensters danach schwarz (EW1, gemessen: Bildmittel 15,7 → 0,0). Das Programm selbst lässt geschlossene
                # Vergleichsfenster ebenso stehen (Eltern halten sie); sie werden nur ausgeblendet.
                if hasattr(w, "reject"):
                    w.reject()
                else:
                    w.close()
            except RuntimeError:
                pass

    # -- Steuerung
    @property
    def aktiv(self):
        return self.ergebnis is None

    @property
    def aktueller(self):
        return self.schritte[self.index] if 0 <= self.index < len(self.schritte) else None

    def start(self):
        vorige = getattr(self.win, "_tutorial", None)
        if vorige is not None and vorige is not self and vorige.aktiv:
            vorige.abbrechen()
        self.win._tutorial = self
        self._zustand = (getattr(self.win, "_reiter", 0), getattr(self.win, "modus", "schnell"))
        if self.teil == "erststart":
            setze_gesehen(self.win, True)
        self.gehe_zu(0)
        return self

    def gehe_zu(self, i):
        if not self.aktiv:
            return
        i = max(0, min(len(self.schritte) - 1, i))
        s = self.schritte[i]
        self.index = i
        try:
            if s.vorher is not None:
                s.vorher(self)
            neu = s.fenster(self) if s.fenster is not None else self.win
            if neu is not self.fenster or self.overlay is None:
                self._overlay_wechseln(neu)
            if neu is self.win:
                self._eigene_schliessen()
            else:
                self._eigene_schliessen(ausser=neu)
            QApplication.processEvents()
            ziele = _rechtecke(self.fenster, s.ziele(self) if s.ziele else [])
            haupt = _rechtecke(self.fenster, s.haupt(self) if s.haupt else [])
            text = _beispiel_texte(self, s) if s.teil == "beispiel" else s.text
            self._abfrage.stop()
            for f_ in self._aufraeumen:
                f_()
            self._aufraeumen = []
            self.merk = s.merke(self) if s.merke is not None else None
            self.erledigt = s.bedingung is None
            self.overlay.setze(s.titel, text, f"{TEIL_NAMEN[self.teil]} · Schritt {i + 1} von {len(self.schritte)}",
                               ziele, haupt, i == 0, i == len(self.schritte) - 1, s.tipp,
                               aufgabe=s.aufgabe if s.bedingung is not None else "", grenze=self._grenze_fuer(s))
            if s.bedingung is not None:
                self._abfrage.start()
            self.overlay.show()
            self.overlay.raise_()
            self.overlay.activateWindow()
            self.overlay.setFocus()
        except AbbruchSchritt:
            self._beenden("abgebrochen")
            return
        except Exception as e:                  # eine Führung darf das Programm nie blockieren
            import traceback
            traceback.print_exc()
            self.fehler = f"{type(e).__name__}: {e}"
            self._beenden("abgebrochen")
            return
        self.geaendert.emit(i)

    def _grenze_fuer(self, s):
        """EW2: Höhe (im Hauptfenster), unter der die Karte stehen muss: Unterkante der ganzen Leiste (Schnellzugriff und Band bleiben
        frei); die 7 Reiter-Schilder dürfen das Band verdecken und stehen direkt unter den Reitern. Zusatzfenster: keine Grenze."""
        w = self.win
        if self.fenster is not w or getattr(w, "top_bar", None) is None:
            return 0
        try:
            if s.kennung in KOPF_SCHILDER:
                kopf = w.step_bar.parentWidget()
                return kopf.mapTo(w, QPoint(0, kopf.height())).y()
            return w.top_bar.mapTo(w, QPoint(0, w.top_bar.height())).y()
        except RuntimeError:
            return 0

    def _pruefe(self):
        """Mitmach-Schritt: ist die Aufgabe erledigt? (Erkennung über den Programmzustand, alle 250 ms)"""
        s = self.aktueller
        if self.erledigt or s is None or s.bedingung is None or self.overlay is None:
            return
        try:
            ok = bool(s.bedingung(self, self.merk))
        except Exception:                       # noqa: BLE001 – eine Abfrage darf nie stören; der Nutzer kann überspringen
            ok = False
        if ok:
            self.erledigt = True
            self._abfrage.stop()
            self.overlay.setze_erledigt()

    def ueberspringen(self):
        """Mitmach-Schritt ohne Erledigung weiter (falls die Erkennung nicht greift)."""
        if self.aktiv:
            self.erledigt = True
            self.weiter()

    def _overlay_wechseln(self, fenster):
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
        self.fenster = fenster
        self.overlay = Overlay(fenster)
        self.overlay.weiter.connect(self.weiter)
        self.overlay.zurueck.connect(self.zurueck)
        self.overlay.abbruch.connect(self.abbrechen)
        self.overlay.ueberspringen.connect(self.ueberspringen)

    def weiter(self):
        if not self.aktiv or not self.erledigt:
            return
        if self.index >= len(self.schritte) - 1:
            self._beenden("fertig")
        else:
            self.gehe_zu(self.index + 1)

    def zurueck(self):
        if self.aktiv and self.index > 0:
            self.gehe_zu(self.index - 1)

    def abbrechen(self):
        if self.aktiv:
            self._beenden("abgebrochen")

    def _beenden(self, grund):
        self.ergebnis = grund
        self._abfrage.stop()
        for f_ in self._aufraeumen:
            f_()
        self._aufraeumen = []
        if self.overlay is not None:
            self.overlay.close()
            self.overlay.deleteLater()
            self.overlay = None
        self._eigene_schliessen()
        w = self.win
        if self._zustand and self.teil not in ("beispiel", "temperatur", "schnapphaken"):       # das Beispiel bleibt geladen; die anderen Teile stellen alles her
            reiter, modus = self._zustand
            try:
                if getattr(w, "modus", modus) != modus:
                    w.set_modus(modus)
                w.set_reiter(reiter)
            except Exception:                   # noqa: BLE001 – Rückstellen darf nie stören
                pass
        if self.arbeitsordner:
            self._arbeitsordner_loesen()
        if getattr(w, "_tutorial", None) is self:
            w._tutorial = None
        self.beendet.emit(grund)

    def _arbeitsordner_loesen(self):
        """Löscht den Arbeitsordner der Führung – bis auf die Arbeitskopie des geladenen Beispiels (N50): das Projekt im
        Hauptfenster verweist auf deren STEP-Datei, Exact liest sie bei jeder Rechnung neu. Der Rest wird beim Programmende
        entfernt (`atexit`)."""
        wurzel, behalten = self.arbeitsordner, self.beispiel_kopie
        self.arbeitsordner = None
        if behalten and os.path.isdir(behalten) and os.path.dirname(os.path.abspath(behalten)) == os.path.abspath(wurzel):
            for n in os.listdir(wurzel):
                p = os.path.join(wurzel, n)
                if os.path.abspath(p) != os.path.abspath(behalten):
                    shutil.rmtree(p, ignore_errors=True)
            atexit.register(shutil.rmtree, wurzel, True)
        else:
            shutil.rmtree(wurzel, ignore_errors=True)

    # -- Bild des aktuellen Schritts (Fenster samt Abdunklung und Karte)
    def bild(self, pfad):
        QApplication.processEvents()
        f, o = self.fenster, self.overlay
        img = f.grab().toImage().convertToFormat(QImage.Format_ARGB32_Premultiplied)
        p = QPainter(img)
        o.render(p, QPoint(0, 0), o.rect(), QWidget.DrawChildren)
        p.end()
        os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
        return img.save(pfad)


# ------------------------------------------------------------------------------------------------ Einstieg
def starte(win, teil="erststart"):
    """Einen Teil der Einführung starten (ersetzt eine laufende Führung)."""
    if teil not in BAUER:
        raise ValueError(f"unbekannter Teil: {teil}")
    return Fuehrung(win, teil).start()


def aktive_fuehrung(win):
    f = getattr(win, "_tutorial", None)
    return f if f is not None and f.aktiv else None


def erststart_pruefen(win, verzoegerung_ms=900, versuche=20):
    """Beim Programmstart: ist die Einführung noch nie gezeigt worden, öffnet sie sich. Wartet, solange ein Dialog offen ist
    (zum Beispiel die Startprüfung). Gibt True zurück, wenn der Erststart eingeplant wurde."""
    if einfuehrung_gesehen(win):
        return False

    def versuch(rest):
        if einfuehrung_gesehen(win) or aktive_fuehrung(win) is not None:
            return
        if (QApplication.activeModalWidget() is not None or not win.isVisible()) and rest > 0:
            QTimer.singleShot(1000, lambda: versuch(rest - 1))
            return
        starte(win, "erststart")
    QTimer.singleShot(verzoegerung_ms, lambda: versuch(versuche))
    return True


def menue_einhaengen(win):
    """Hilfe → Einführung anzeigen ▸ (sieben Teile)."""
    sub = win.hilfe_menu.addMenu("Einführung anzeigen")
    win.einfuehrung_menue = sub
    win.einfuehrung_aktionen = {}
    for teil, name in TEILE:
        a = sub.addAction(name, lambda t=teil: starte(win, t))
        win.einfuehrung_aktionen[teil] = a
    return sub
