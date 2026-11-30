"""Einheitensystem der Oberfläche (F16, ab v4.2.27).

INTERN bleibt alles in mm, N, MPa (Solver, Projektdateien, Python-Schnittstelle, Ergebnisfelder). Dieses Modul rechnet
nur an der Oberfläche um: Eingaben (Anzeigeeinheit → intern), Anzeigen (intern → Anzeigeeinheit) und Beschriftungen.

Wählbar sind je Größenart:
  Länge    mm | m
  Kraft    N | kN
  Spannung MPa | GPa
  Moment   Nm | Nmm
Abgeleitete Größen folgen daraus (Fläche, Volumen, Bettung = Kraft/Länge³, Energie = Kraft·Länge).
Voreinstellung = mm, N, MPa, Nm = Stand bis v4.2.26; dann ist jede Umrechnung der Faktor 1 und die Oberfläche
bleibt unverändert.
"""

# Größenart -> {Einheit: Faktor Anzeige = intern · Faktor}
_LAENGE = {"mm": 1.0, "m": 1e-3}
_KRAFT = {"N": 1.0, "kN": 1e-3}
_SPANNUNG = {"MPa": 1.0, "GPa": 1e-3}
_MOMENT = {"Nm": 1.0, "Nmm": 1e3}          # interne Momenteinheit der Lastwerte ist Nm (wie bisher im Projekt)

WAHL = {
    "laenge": ("Länge", list(_LAENGE)),
    "kraft": ("Kraft", list(_KRAFT)),
    "spannung": ("Spannung", list(_SPANNUNG)),
    "moment": ("Moment", list(_MOMENT)),
}
STANDARD = {"laenge": "mm", "kraft": "N", "spannung": "MPa", "moment": "Nm"}
_TABELLEN = {"laenge": _LAENGE, "kraft": _KRAFT, "spannung": _SPANNUNG, "moment": _MOMENT}

_aktuell = dict(STANDARD)

# Größenarten für Umrechnung und Beschriftung (Kürzel in Textvorlagen: {L} {F} {S} {M} {A} {V} {C} {E} {D})
ARTEN = ("L", "F", "S", "M", "A", "V", "C", "E", "D", "W", "T", "LAM", "H", "Q", "P", "Tc", "Eps")

# Wärme (TM1, Doku 60 § 3): Der Anwender gibt gewohnte SI-Werte ein; INTERN gilt das System mm, N, s, mW (Energie N·mm = mJ,
# Leistung mW), wie es die Wärmerechnung braucht. Anzeige = intern · Faktor, die Wärmeeinheiten sind nicht umschaltbar.
#   LAM  Wärmeleitfähigkeit        W/(m·K)   = mW/(mm·K)      Faktor 1
#   H    Wärmeübergang (h, h_c)    W/(m²·K)  = 1e-3 mW/(mm²·K)  Faktor 1000
#   Q    Wärmestromdichte          W/m²      = 1e-3 mW/mm²      Faktor 1000
#   P    Heizleistung              W         = 1e3 mW           Faktor 1e-3
#   Tc   Temperatur absolut        °C        (Faktor 1)
#   Eps  Emissionsgrad ε (TM6)     –         (Faktor 1, dimensionslos)
_WAERME_FAKTOR = {"LAM": 1.0, "H": 1000.0, "Q": 1000.0, "P": 1e-3, "Tc": 1.0, "Eps": 1.0}
_WAERME_EINHEIT = {"LAM": "W/(m·K)", "H": "W/(m²·K)", "Q": "W/m²", "P": "W", "Tc": "°C", "Eps": "–"}


def aktuell():
    """Aktuelles System als Kopie: {'laenge': 'mm', 'kraft': 'N', 'spannung': 'MPa', 'moment': 'Nm'}."""
    return dict(_aktuell)


def ist_standard():
    return _aktuell == STANDARD


def setze(system):
    """System setzen (unbekannte/fehlende Einträge → Standard). Rückgabe: True, wenn sich etwas geändert hat."""
    neu = dict(STANDARD)
    for k, v in (system or {}).items():
        if k in _TABELLEN and v in _TABELLEN[k]:
            neu[k] = v
    geaendert = neu != _aktuell
    _aktuell.clear()
    _aktuell.update(neu)
    return geaendert


def zuruecksetzen():
    return setze(STANDARD)


def fuer_projekt():
    """Für die Projektdatei: das gewählte System."""
    return aktuell()


def aus_projekt(daten):
    """Aus der Projektdatei laden; fehlt der Eintrag (altes Projekt), gilt der heutige Stand mm/N/MPa/Nm."""
    return setze(daten if isinstance(daten, dict) else None)


# ---------------------------------------------------------------------------------------------------- Faktoren
def _f(tab, wahl):
    return _TABELLEN[tab][_aktuell[tab]] if wahl is None else _TABELLEN[tab][wahl]


def faktor(art):
    """Anzeigewert = interner Wert · faktor(art). Art: L Länge, F Kraft, S Spannung, M Moment, A Fläche, V Volumen,
    C Bettung (Kraft/Länge³), E Energie/Nachgiebigkeit (Kraft·Länge, intern Nmm), D Dichte, W Wegbezogenes (s. u.)."""
    fl, fk, fs, fm = _f("laenge", None), _f("kraft", None), _f("spannung", None), _f("moment", None)
    if art == "L":
        return fl
    if art == "F":
        return fk
    if art == "S":
        return fs
    if art == "M":
        return fm
    if art == "Mn":                      # Moment, das intern in Nmm vorliegt (Lagerreaktionen); Standardsystem: wie bisher Nmm
        return 1.0 if ist_standard() or _aktuell["moment"] == "Nmm" else 1e-3
    if art == "A":
        return fl ** 2
    if art == "V":
        return fl ** 3
    if art == "C":
        return fk / fl ** 3
    if art == "E":                       # intern N·mm; angezeigt in kN·m bzw. N·mm … je nach Kraft/Länge
        return fk * fl
    if art == "D":                       # intern g/cm³ (= t/m³); im Meter-System kg/m³ (Zahl · 1000)
        return 1000.0 if _aktuell["laenge"] == "m" else 1.0
    if art == "W":                       # Weg zwischen zwei Messpunkten wie Länge
        return fl
    if art == "T":                       # Temperaturdifferenz: immer K (Differenz in K = Differenz in °C)
        return 1.0
    if art in _WAERME_FAKTOR:            # Wärme (TM1): feste SI-Anzeige, intern mm-N-s-mW
        return _WAERME_FAKTOR[art]
    raise ValueError(f"unbekannte Größenart {art!r}")


def einheit(art):
    """Einheitentext der Größenart im aktuellen System, z. B. 'MPa', 'mm²', 'kN/m³'."""
    l, k, s, m = _aktuell["laenge"], _aktuell["kraft"], _aktuell["spannung"], _aktuell["moment"]
    if art in ("L", "W"):
        return l
    if art == "F":
        return k
    if art == "S":
        return s
    if art == "M":
        return m
    if art == "Mn":
        return "Nmm" if ist_standard() else m
    if art == "A":
        return f"{l}²"
    if art == "V":
        return f"{l}³"
    if art == "C":
        return f"{k}/{l}³"
    if art == "E":
        return f"{k}·{l}" if (k, l) != ("N", "mm") else "Nmm"
    if art == "D":
        return "kg/m³" if l == "m" else "g/cm³"
    if art == "T":
        return "K"
    if art in _WAERME_EINHEIT:
        return _WAERME_EINHEIT[art]
    raise ValueError(f"unbekannte Größenart {art!r}")


def anzeige(wert, art):
    """Interner Wert → Zahl in der Anzeigeeinheit."""
    return wert * faktor(art)


def intern(wert, art):
    """Eingegebene Zahl (Anzeigeeinheit) → interner Wert (mm, N, MPa, Nm). Auf 12 gültige Stellen gerundet, damit aus
    5 kN genau 5000 N werden und nicht 4999,999999999999 (Faktoren wie 1e-3 sind binär nicht exakt)."""
    f = faktor(art)
    if f == 1.0:
        return wert
    return float(f"{wert / f:.12g}")


def mit_einheit(wert, art, fmt="g"):
    """'12,5 kN' – interner Wert, formatiert in der Anzeigeeinheit (BF3: Dezimalkomma, nie Exponentenschreibweise)."""
    from src import zahlformat as ZF
    return f"{ZF.formatiere(anzeige(wert, art), fmt)} {einheit(art)}"


def text(vorlage):
    """Beschriftung aus Vorlage: 'Punkt ({L}):' → 'Punkt (mm):'. Nicht erkannte Klammern bleiben unverändert."""
    out = vorlage
    for a in ARTEN:
        marke = "{" + a + "}"
        if marke in out:
            out = out.replace(marke, einheit(a))
    return out


# --------------------------------------------------------------------------- Zahlenfelder (Text, Dezimalkomma)
def zahl_lesen(feld_text, art):
    """Text eines Eingabefelds (Anzeigeeinheit, Komma oder Punkt) → interner Wert. ValueError bei ungültiger Zahl."""
    return intern(float(str(feld_text).replace(",", ".")), art)


def zahl_text(wert_intern, art, stellen=10):
    """Interner Wert → Text für ein Eingabefeld in der Anzeigeeinheit, ohne Rundungsreste (0.30000000000000004)."""
    return f"{round(anzeige(float(wert_intern), art), stellen):g}"


# ------------------------------------------------------------------------- Ergebnisarten (Namen mit Einheit)
# Das interne Feld heißt z. B. "Spannung Von-Mises (MPa)" und bleibt Schlüssel in Netzen, Vergleich und Export;
# angezeigt wird der Name mit der Einheit des gewählten Systems.
_FELD_EINHEIT = {"(MPa)": "S", "(mm)": "L"}


def feld_art(name):
    """Größenart eines Ergebnisfeldes aus seinem Namen ('Spannung … (MPa)' → 'S'), sonst None (%, °, -, …)."""
    n = str(name)
    for suffix, art in _FELD_EINHEIT.items():
        if n.endswith(suffix):
            return art
    return None


def feld_anzeigename(name):
    """Ergebnisname mit der Einheit des aktuellen Systems; im Standardsystem unverändert."""
    n = str(name)
    art = feld_art(n)
    if art is None or ist_standard():
        return n
    suffix = "(MPa)" if art == "S" else "(mm)"
    return n[: -len(suffix)] + f"({einheit(art)})"


def feld_einheit(name):
    """Einheit eines Ergebnisfeldes im aktuellen System ('Spannung … (MPa)' → 'GPa'; '(%)' → '%'; ohne Einheit → '')."""
    art = feld_art(name)
    if art is not None:
        return einheit(art)
    n = str(name).rstrip()
    if n.endswith(")") and "(" in n:
        return n[n.rindex("(") + 1:-1]
    return ""


def feld_faktor(name):
    """Faktor Anzeige/intern eines Ergebnisfeldes (1 für %, °, -)."""
    art = feld_art(name)
    return 1.0 if art is None else faktor(art)
