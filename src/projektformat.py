"""Projektformat: Versionsnummer, Migration alter Projekte, Meldung bei neueren Projekten (PR9, Doku 40 „Projektformat“).

Ohne Qt, ohne Rechnung – arbeitet nur auf dem aus der Projektdatei gelesenen Wörterbuch.

Formatnummern (Schlüssel `projekt_format`):
  1  Stand bis v4 und v5.0 – der Schlüssel fehlt in der Datei.
  2  seit v5.1.0 – Schlüssel `projekt_format` und `programm_version`; E-Modul immer in MPa (`material_units`).

Regeln:
* Ein Projekt mit **kleinerer** Nummer wird beim Laden in den Speicher umgestellt (`migriere`); die Datei auf der Platte
  bleibt unverändert, bis der Nutzer speichert – dabei wird die alte Fassung als Sicherungskopie daneben gelegt
  (`sicherung_vor_ueberschreiben`).
* Ein Projekt mit **größerer** Nummer lädt diese Programmversion nicht (`ProjektZuNeu`): sie würde Teile still verlieren
  und beim Speichern die neuere Datei beschädigen.
* Was die Ladefunktion für fehlende Schlüssel ohnehin selbst ergänzt (Kennung `art` der Randbedingungen, `units`,
  `grid_frame`, `contacts` …), bleibt dort; die Migration enthält nur Umwandlungen, die Werte ändern."""
import copy
import os
import shutil

from src.version import PROGRAMM_VERSION

FORMAT_AKTUELL = 2
FORMAT_OHNE_ANGABE = 1


class ProjektFormatFehler(Exception):
    """Basis: Projektdatei nicht verwendbar; `str(e)` ist eine fertige Meldung für den Nutzer (Ursache und Abhilfe)."""


class ProjektZuNeu(ProjektFormatFehler):
    def __init__(self, format_datei, programm_datei=None):
        self.format_datei = format_datei
        self.programm_datei = programm_datei
        von = f" (gespeichert mit Programmversion {programm_datei})" if programm_datei else ""
        super().__init__(
            f"Dieses Projekt wurde mit einer neueren Programmversion gespeichert{von}: Projektformat {format_datei}, "
            f"diese Version {PROGRAMM_VERSION} versteht höchstens Format {FORMAT_AKTUELL}.\n\n"
            "Würde das Projekt hier geöffnet und gespeichert, gingen Einstellungen verloren. "
            "Abhilfe: das Programm auf die neueste Version aktualisieren.")


class ProjektUngueltig(ProjektFormatFehler):
    pass


def format_von(daten):
    """Formatnummer des Projekts (fehlt der Schlüssel: 1). Unlesbare Angabe -> ProjektUngueltig."""
    if not isinstance(daten, dict):
        raise ProjektUngueltig("Die Datei ist kein FEM-Projekt (der Inhalt ist keine Projektbeschreibung).")
    wert = daten.get("projekt_format", FORMAT_OHNE_ANGABE)
    try:
        n = int(wert)
    except (TypeError, ValueError):
        raise ProjektUngueltig(f"Ungültige Formatangabe im Projekt: „{wert}“.") from None
    if n < 1:
        raise ProjektUngueltig(f"Ungültige Formatangabe im Projekt: „{wert}“.")
    return n


def kopfzeilen():
    """Schlüssel, die jedes gespeicherte Projekt trägt."""
    return {"projekt_format": FORMAT_AKTUELL, "programm_version": PROGRAMM_VERSION}


def _e_modul_in_mpa(daten, hinweise):
    """Projekte vor dem Einheiten-Fix speicherten E in GPa (210 für Stahl), obwohl der Löser MPa erwartet – Verformungen
    waren 1000-mal zu groß. Erkennung über das Fehlen von `material_units` == "MPa" (wie bisher in der Ladefunktion)."""
    if daten.get("material_units") == "MPa":
        return
    n = 0
    if isinstance(daten.get("material"), dict):
        daten["material"]["E"] = float(daten["material"].get("E", 210.0)) * 1000.0
        n += 1
    pm = daten.get("part_materials")
    if isinstance(pm, dict):
        for v in pm.values():
            if isinstance(v, dict):
                v["E"] = float(v.get("E", 210.0)) * 1000.0
                n += 1
    daten["material_units"] = "MPa"
    if n:
        hinweise.append(f"E-Modul von GPa nach MPa umgerechnet ({n} Werkstoff{'e' if n != 1 else ''}).")


def _v1_nach_v2(daten, hinweise):
    _e_modul_in_mpa(daten, hinweise)


_SCHRITTE = {1: _v1_nach_v2}          # Formatnummer -> Umwandlung auf die nächste Nummer


def migriere(daten):
    """Projektwörterbuch auf `FORMAT_AKTUELL` bringen. Rückgabe: (neues Wörterbuch, Liste deutscher Hinweise). Das Original
    wird nicht verändert; ein Projekt im aktuellen Format kommt unverändert (Kopie, ohne Hinweise) zurück.
    Neueres Format -> ProjektZuNeu."""
    n = format_von(daten)
    if n > FORMAT_AKTUELL:
        raise ProjektZuNeu(n, daten.get("programm_version"))
    neu = copy.deepcopy(daten)
    hinweise = []
    alt = n
    while n < FORMAT_AKTUELL:
        _SCHRITTE[n](neu, hinweise)
        n += 1
    if alt < FORMAT_AKTUELL:
        neu["projekt_format"] = FORMAT_AKTUELL
        neu["programm_version"] = PROGRAMM_VERSION
        hinweise.insert(0, f"Projekt aus Format {alt} auf Format {FORMAT_AKTUELL} umgestellt (in der Datei erst nach dem "
                           "Speichern; die alte Fassung bleibt dann als Sicherungskopie daneben).")
    return neu, hinweise


def format_der_datei(pfad):
    """Formatnummer einer vorhandenen Projektdatei auf der Platte (None: keine/unlesbare Datei)."""
    import json
    try:
        with open(pfad, "r", encoding="utf-8") as f:
            return format_von(json.load(f))
    except (OSError, ValueError, ProjektFormatFehler):
        return None


def sicherung_vor_ueberschreiben(pfad):
    """Liegt unter `pfad` ein Projekt in älterem Format (oder ohne Angabe), die Datei als `<Datei>.format<N>.bak`
    daneben kopieren, bevor sie überschrieben wird. Eine schon vorhandene Sicherung bleibt (die älteste Fassung gilt).
    Rückgabe: Pfad der Sicherung oder None (nichts zu tun / nicht möglich – Speichern darf daran nie scheitern)."""
    n = format_der_datei(pfad)
    if n is None or n >= FORMAT_AKTUELL:
        return None
    ziel = f"{pfad}.format{n}.bak"
    if os.path.exists(ziel):
        return None
    try:
        shutil.copy2(pfad, ziel)
    except OSError:
        return None
    return ziel
