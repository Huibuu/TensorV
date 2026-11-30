"""Hilfsfunktionen und Konstanten aus `main.py`, die von den Teilen des Hauptfensters gemeinsam gebraucht werden
(N3, A3): Flächen-Hash, Beschriftung und Einheiten der Randbedingungen, Speicher-Schlüssel. Wörtlich verschoben."""
import numpy as np

from PySide6.QtCore import Qt

from src import units as UN
from src import zahlformat as ZF
from src.ui import anzeige_komma as _AK

_AK.installieren()      # UB3 (N141/N151): Dezimalkomma in allen Anzeigetexten
from src.bc_arten import ANZEIGE_NAMEN, Art, art_aus_text, TEXTE as ART_TEXTE
from src.materials import bibliothek
from src.physics.contact import (TYPE_LABELS as CONTACT_TYPE_LABELS, BONDED, NO_SEPARATION, FRICTIONLESS, FRICTIONAL,
                                 NUR_WAERME)


# Einheitensystem: mm, N, MPa (N/mm²), t/mm³. E-Modul wird in MPa gespeichert.
MATERIAL_UNITS = "MPa"


def face_hash(face):
    """Sitzungsübergreifend stabile ID einer CAD-Fläche (Typ, Fläche, Schwerpunkt)."""
    geom_type = str(face.geom_type).split('.')[-1]
    area = face.area
    center = face.center()
    return f"{geom_type}_{area:.3f}_{center.X:.3f}_{center.Y:.3f}_{center.Z:.3f}"


def flaechen_toleranzen(diagonale):
    """N15: Toleranzen der toleranten Flächensuche (Fläche in mm², Koordinaten in mm) relativ zur Modelldiagonale.
    Bei 100 mm Diagonale wie bisher 0,01; Mikroteile strenger, Großteile großzügiger. Nie unter der Rundung des
    Hashes (0,001): sonst fände eine nur anders gerundete Fläche sich selbst nicht."""
    s = min(max(float(diagonale or 100.0) / 100.0, 0.1), 100.0)
    return max(1e-2 * s * s, 2e-3), max(1e-2 * s, 2e-3)


def flaechen_abstand(a, b, tol_a, tol_k):
    """Größter auf seine Toleranz bezogener Unterschied zweier Hash-Werte [Fläche, X, Y, Z]; ≤ 1 = gleich."""
    return max(abs(a[0] - b[0]) / tol_a, float(np.max(np.abs(np.asarray(a[1:]) - np.asarray(b[1:])))) / tol_k)


def parse_face_hash(h):
    """'Typ_Fläche_X_Y_Z' → (Typ, np.array([Fläche, X, Y, Z])) oder None."""
    try:
        parts = str(h).split('_')
        return parts[0], np.array([float(v) for v in parts[-4:]])
    except Exception:
        return None


EXTRA_BC_KEYS = ("bedding", "bed_material", "bed_thickness", "cyl_lock", "hinge_point", "hinge_axis", "rp_gesperrt", "rp_wert", "rp_kopplung", "rp_achsen", "rp_achse_aus", "remote_point", "remote_moment", "load_point", "load_edge", "load_case", "load_cases", "schrumpfen", "schritt", "schritte", "t_umgebung", "kraft_richtung")   # werden gespeichert und beim Laden übernommen


def _anz_zahl(v, art):
    """Interner Wert → Zahl der Anzeigeeinheit; im Standardsystem (mm, N, MPa, Nm) der Wert unverändert."""
    if UN.ist_standard() and UN.faktor(art) == 1.0:       # Wärmegrößen (TM1) haben auch im Standardsystem einen Faktor
        return v
    return round(UN.anzeige(v, art), 10)


# Beschriftung von Vektorwerten je Kennung (sonst „Vektor …“); A2/M1: Kennung statt Teilstring des Texts
_VEKTOR_PRAEFIX = {Art.MOMENT: "Drehmoment", Art.LAGERLAST: "Lagerlast", Art.FERNLAST: "Remote-Kraft",
                   Art.STARRE_KOPPLUNG: "Starre Kopplung", Art.PUNKTLAST: "Punktlast", Art.KANTENLAST: "Kantenlast",
                   Art.FERNPUNKT_LAST: "Fernpunkt-Last"}


def _art_oder_none(bc_type, subtype, art=None):
    """Kennung für Anzeige und Einheiten: `art`, sonst aus dem Text (bc_arten); unbekannt → None (allgemeine Anzeige)."""
    try:
        return Art(art) if art is not None else art_aus_text(bc_type, subtype)
    except ValueError:
        return None


def waerme_display(art, value, t_umgebung=None):
    """Beschriftung einer Wärme-Randbedingung (TM1): „T = 80 °C“, „h = 10 W/(m²·K), T∞ = 20 °C“, „P = 25 W“,
    „q = 1000 W/m²“. Werte intern (mW-System, units.py), angezeigt in W/m²/K usw."""
    art = Art(art)
    try:
        v = float(value)
    except (TypeError, ValueError):
        return f"{value}"
    if art == Art.TEMP_FLAECHE:
        return f"T = {v:g} °C"
    if art == Art.KONVEKTION:
        t = "" if t_umgebung is None else f", T∞ = {float(t_umgebung):g} °C"
        return f"h = {round(UN.anzeige(v, 'H'), 10):g} W/(m²·K){t}"
    if art == Art.STRAHLUNG:
        t = "" if t_umgebung is None else f", T∞ = {float(t_umgebung):g} °C"
        return f"ε = {round(v, 10):g}{t}"
    if art == Art.WAERMESTROM:
        return f"P = {round(UN.anzeige(v, 'P'), 10):g} W"
    return f"q = {round(UN.anzeige(v, 'Q'), 10):g} W/m²"


def bc_display_text(bc_type, subtype, value, art=None, t_umgebung=None):
    """Einheitliche Beschriftung einer Randbedingung (Baum, Laden, Bearbeiten). Werte intern (mm, N, MPa, Nm),
    angezeigt in den gewählten Einheiten (F16). `art`: Kennung (A2), sonst aus dem Text abgeleitet."""
    subtype = subtype or ""
    if bc_type == "support":
        return subtype
    art_ = _art_oder_none(bc_type, subtype, art)
    if bc_type == "thermal" and art_ is not None:
        return waerme_display(art_, value, t_umgebung)
    if art_ == Art.FERNPUNKT_LAST and isinstance(value, (list, tuple)):      # LG2: kurz „Fernpunkt-Last 2 kN“ (Einzelheiten im Tooltip)
        f_ = float(np.linalg.norm([0.0 if v is None else float(v) for v in value]))
        return f"Fernpunkt-Last {_anz_zahl(f_, 'F'):g} {UN.einheit('F')}"
    if isinstance(value, (list, tuple)):
        art = "M" if art_ == Art.MOMENT else ("L" if bc_type == "displacement" else "F")
        vals = _WerteListe(None if v is None else _anz_zahl(float(v), art) for v in value)   # None = frei (Verschiebung)
        u = UN.einheit(art)
        return f"{_VEKTOR_PRAEFIX.get(art_, 'Vektor')} {vals} {u}"
    try:
        v = float(value)
    except (TypeError, ValueError):
        return f"{subtype} {value}"
    if art_ == Art.DRUCK:
        return f"{_anz_zahl(v, 'S')} {UN.einheit('S')}"
    if art_ == Art.SCHRAUBE:
        return f"Schraubenvorspannung {_anz_zahl(v, 'F')} {UN.einheit('F')}"
    if bc_type == "displacement":
        return f"{_anz_zahl(v, 'L')} {UN.einheit('L')}"
    return f"{_anz_zahl(v, 'F')} {UN.einheit('F')}"


def fernpunkt_kurztext(extra):
    """Baumtext eines Fernpunkts (RP1, LG2): „Gelenk (Kugel)“, „Gelenk (Achse)“ oder „Fernpunkt“, bei nachgiebiger Anbindung
    mit „ (nachgiebig)“. Die gesperrten Richtungen stehen im Tooltip (`bc_tooltip`)."""
    extra = extra or {}
    g = list(extra.get("rp_gesperrt") or [True] * 6)
    w = extra.get("rp_wert")
    ohne_wert = not (w and any(abs(float(x or 0.0)) > 0.0 for x in w))
    if all(g[:3]) and ohne_wert and not any(g[3:]):
        t = "Gelenk (Kugel)"
    elif all(g[:3]) and ohne_wert and sum(1 for x in g[3:] if x) == 2:
        t = "Gelenk (Achse)"
    else:
        t = "Fernpunkt"
    return t + (" (nachgiebig)" if extra.get("rp_kopplung") == "nachgiebig" else "")


def bc_tooltip(bc):
    """Langer Text zu einer Randbedingung für den Tooltip im Baum (LG2: der Baumtext selbst ist kurz). Leer, wenn der
    Kurztext schon alles sagt."""
    from src.bc_arten import fernpunkt_text
    try:
        art = Art(bc["art"]) if bc.get("art") is not None else art_aus_text(bc.get("type"), bc.get("subtype"),
                                                                              bc.get("load_point"), bc.get("load_edge"))
    except (ValueError, KeyError, TypeError):
        return ""
    zeilen = []
    pt = bc.get("hinge_point") if art == Art.FERNPUNKT else bc.get("remote_point")
    if art == Art.FERNPUNKT:
        zeilen.append("Fernpunkt / Gelenk: " + fernpunkt_text(bc.get("rp_gesperrt") or [True] * 6, bc.get("rp_wert")))
        if bc.get("rp_achse_aus") == "zylinder":
            zeilen.append("Achse: Achse der gewählten Bohrung/Zylinderfläche")
        elif bc.get("rp_achsen") is not None:
            zeilen.append("Achse (Richtung 1): (" + "; ".join(f"{c:+.3f}" for c in bc["rp_achsen"][0]) + ")")
        zeilen.append("Punkt: " + ("(" + "; ".join(f"{UN.anzeige(float(c), 'L'):.4g}" for c in pt) + f") {UN.einheit('L')}"
                                   if pt is not None else "Flächenschwerpunkt"))
        zeilen.append("Anbindung: " + ("nachgiebig (Fläche verformt sich)" if bc.get("rp_kopplung") == "nachgiebig"
                                       else "starr (Fläche bleibt eben)"))
    elif art == Art.FERNPUNKT_LAST:
        v = bc.get("value")
        if isinstance(v, (list, tuple)):
            zeilen.append("Kraft: (" + "; ".join(f"{_anz_zahl(0.0 if c is None else float(c), 'F'):g}" for c in v)
                          + f") {UN.einheit('F')}")
        mo = bc.get("remote_moment")
        if mo is not None and any(abs(float(c)) > 0 for c in mo):
            zeilen.append("Moment: (" + "; ".join(f"{_anz_zahl(float(c), 'M'):g}" for c in mo) + f") {UN.einheit('M')}")
        if pt is not None:
            zeilen.append("Punkt: (" + "; ".join(f"{UN.anzeige(float(c), 'L'):.4g}" for c in pt) + f") {UN.einheit('L')}")
        zeilen.append("Anbindung: " + ("nachgiebig (Fläche verformt sich)" if bc.get("rp_kopplung") == "nachgiebig"
                                       else "starr (Fläche bleibt eben)"))
    return "\n".join(zeilen)


def bc_art(bc):
    """Größenart (units.py) des Wertes einer Randbedingung: L Verschiebung, M Drehmoment, S Druck, sonst F Kraft."""
    if bc.get("type") == "displacement":
        return "L"
    if bc.get("type") == "temperature":
        return "T"
    art = _art_oder_none(bc.get("type"), bc.get("subtype"), bc.get("art"))
    if bc.get("type") == "thermal" and art is not None:
        return dict(zip(WAERME_ARTEN, WAERME_ART)).get(art, "F")
    if art == Art.MOMENT:
        return "M"
    if art == Art.DRUCK:
        return "S"
    return "F"


def bc_anzeige(bc):
    """Beschriftung einer gespeicherten Randbedingung im aktuellen Einheitensystem. Der gespeicherte Text („display“)
    steht in den Einheiten zur Speicherzeit – maßgeblich ist der interne Wert."""
    if bc.get("type") in ("support", "temperature", "thermal") or bc.get("value") in (None, ""):
        return bc.get("display") or bc.get("subtype") or ""
    return bc_display_text(bc.get("type"), bc.get("subtype"), bc.get("value"), bc.get("art"))


class _WerteListe(list):
    """Liste für die Beschriftung: freie Komponenten (None, vorgegebene Verschiebung) erscheinen als „frei“."""
    def __str__(self):
        return "[" + ", ".join("frei" if v is None else repr(v) for v in self) + "]"

    __format__ = lambda self, spec: str(self)


def bc_tree_label(bc_type, display):
    if bc_type == "temperature":
        return f"Temperatur [{display}]"
    if bc_type == "thermal":
        return f"Wärme [{display}]"
    return f"{'Lager' if bc_type == 'support' else ('Verschiebung' if bc_type == 'displacement' else 'Kraft')} [{display}]"


# ---- aus main.py verschoben (N3, A4): Auswahllisten der Randbedingungen, Kontakttypen, Einheiten-Hilfen ----
CONTACT_TYPES = [BONDED, NO_SEPARATION, FRICTIONLESS, FRICTIONAL, NUR_WAERME]
CONTACT_HELP = {
    BONDED: "Fest verbunden – keine Relativbewegung (wie verklebt/verschweißt). Linear, keine Iteration.",
    NO_SEPARATION: "Darf reibungsfrei gleiten, aber nicht abheben. Linear, keine Iteration.",
    FRICTIONLESS: "Darf gleiten und abheben, überträgt nur Druck. Nichtlinear (Kontaktiteration).",
    FRICTIONAL: "Haften oder Gleiten nach Coulomb (|τ| ≤ μ·p), Abheben möglich. Nichtlinear.",
    NUR_WAERME: "Nur Wärmeübergang zwischen den gewählten Flächen – keine mechanische Wirkung (die Bauteile halten sich "
                "dort nicht und können sich durchdringen). Wirkt nur in der Temperaturrechnung (Rapid und Exact).",
}

# WG1 (Anwender: „ein verbundener Kontakt sollte immer Wärme weiterleiten, da steht nicht, was er macht“): jede
# Kontaktart sagt im Kontaktfenster in einfachen Worten, was sie mechanisch UND thermisch macht. Das Verhalten ist in Rapid
# und Exact gleich (Doku 60 § 4.3; Prüfung tests/test_wg1.py, zwei Blöcke je Art).
KONTAKT_WIRKUNG = {
    BONDED: ("Mechanisch: fest verbunden, wie verklebt oder verschweißt – die Flächen bewegen sich gemeinsam.",
             "Wärme: fließt immer vollständig über die Berührflächen (ideal, ohne Temperatursprung)."),
    NO_SEPARATION: ("Mechanisch: die Flächen gleiten reibungsfrei aufeinander, heben aber nicht ab "
                    "(für Teile, die verbunden bleiben, z. B. die Fuge am Kühlkörper).",
                    "Wärme: fließt über die Berührflächen."),
    FRICTIONLESS: ("Mechanisch: die Flächen dürfen gleiten und abheben, übertragen nur Druck.",
                   "Wärme: fließt über die Flächen, die sich im Suchabstand gegenüberliegen (auch bei kleinem Spalt)."),
    FRICTIONAL: ("Mechanisch: Haften oder Gleiten mit Reibung, Abheben möglich.",
                 "Wärme: fließt über die Flächen, die sich im Suchabstand gegenüberliegen (auch bei kleinem Spalt)."),
    NUR_WAERME: ("Mechanisch: keine Wirkung – die Bauteile halten sich hier nicht (Halterung anderswo nötig) und können "
                 "sich durchdringen.",
                 "Wärme: fließt über die gewählten Flächen, z. B. Wärmeleitpaste oder Wärmeleitfolie."),
}


def kontakt_wirkung_text(typ, waerme=True, h_c_anzeige=None):
    """WG1: zwei Zeilen „Mechanisch: …“ / „Wärme: …“ für das Kontaktfenster. `waerme` = Kästchen „Überträgt Wärme“,
    `h_c_anzeige` = eingegebener Wärmeübergang in W/(m²·K) (None/leer = ideal)."""
    mech, waerme_txt = KONTAKT_WIRKUNG.get(typ, ("", ""))
    if typ == BONDED:
        return f"{mech}\n{waerme_txt}"
    if typ != NUR_WAERME and not waerme:
        return f"{mech}\nWärme: fließt hier NICHT – die Fuge ist wärmedicht (Kästchen „Überträgt Wärme“ aus)."
    if h_c_anzeige in (None, ""):
        stufe = " Ideal, ohne Temperatursprung (Feld h_c leer)."
    else:
        try:
            stufe = f" Mit Wärmeübergang h_c = {float(h_c_anzeige):g} W/(m²·K) – kleiner Temperatursprung an der Fuge."
        except (TypeError, ValueError):
            stufe = ""
    return f"{mech}\n{waerme_txt}{stufe}"

# TM3 (Doku 60 § 4.3): Wärmeübergang h_c an Kontakten – Richtwerte im Dialog (W/(m²·K))
WAERME_HC_RICHTWERTE = ("Richtwerte h_c: Metall auf Metall trocken 2 000–10 000 W/(m²·K), mit Wärmeleitpaste "
                        "10 000–50 000, Luftspalt 0,1 mm ≈ 260 (Luft λ 0,026 W/(m·K) / Spalt). Leer = ideal (keine "
                        "Temperaturstufe an der Fuge).")


def waerme_kontakt_text(c):
    """TM3: Kurztext zum Wärmeübergang eines Kontakts für Baum und Prüfliste („Wärme ideal“, „h_c 500 W/(m²·K)“,
    „ohne Wärme“); Verbund leitet immer ideal (gemeinsames Netz) → „“."""
    t = c.get("type", BONDED)
    if t == BONDED:
        return ""
    if t != NUR_WAERME and c.get("waerme", True) is False:
        return "ohne Wärme"
    h = c.get("h_c")
    if h in (None, ""):
        return "Wärme ideal"
    return f"h_c {round(UN.anzeige(float(h), 'H'), 6):g} W/(m²·K)"


def _klammern_weg(t):
    """Text ohne Klammerzusätze („Reibungsfrei (Abheben möglich)“ → „Reibungsfrei“), auch geschachtelt."""
    import re
    alt = None
    while alt != t:
        alt = t
        t = re.sub(r"\s*\([^()]*\)", "", t)
    return t.strip()


def kontakt_art_kurz(c):
    """SL1: Art eines Kontakts kurz für den Baum („Verbund“, „Reibungsfrei“, „Reibung μ=0.3“, „Nur Wärme“)."""
    t = c.get("type", BONDED)
    if t == NUR_WAERME:
        return "Nur Wärme"
    art = _klammern_weg(str(CONTACT_TYPE_LABELS.get(t, t)))
    if t == FRICTIONAL:
        art += f" μ={float(c.get('mu', 0.2)):g}"
    return art


def baum_kurztext(text):
    """SL1: kurzer Text einer Baumzeile (Kontakt, Lager, Last); der volle Text steht im Tooltip.
    „Kontakt: A ↔ B – Reibungsfrei (Abheben möglich), h_c 5000 W/(m²·K)“ → „Reibungsfrei: A ↔ B“,
    „Lager [Gelenk Achse (Translation gesperrt, Drehung um Achse frei)]“ → „Lager: Gelenk Achse“."""
    import re
    t = str(text)
    if t.startswith("Kontakt: ") or t.startswith("Wärmeübergang: "):
        nur_waerme = t.startswith("Wärmeübergang: ")
        paar, _, art = t.split(": ", 1)[1].partition(" – ")
        if nur_waerme:
            art = "Nur Wärme"
        teile = [_klammern_weg(x) for x in art.split(", ")]
        kurz = teile[0] + "".join(" " + x.replace(" = ", "=") for x in teile[1:] if x.startswith("μ"))
        return f"{kurz}: {paar}" if art else paar
    m = re.match(r"^([^\[\]]+?) \[(.*)\](.*)$", t)
    if m and m.group(1) in ("Lager", "Kraft", "Verschiebung", "Temperatur", "Wärme"):
        inhalt = m.group(2)
        if m.group(1) != "Wärme":                       # BF3 (N160): bei Wärme gehört „(m²·K)“ zur Einheit von h, nicht zu einem Zusatz
            inhalt = _klammern_weg(inhalt)
        return f"{m.group(1)}: {inhalt}{m.group(3)}"
    return t


def contact_label(c, names):
    a = names[c["part_a"]] if c["part_a"] < len(names) else f"Bauteil {c['part_a'] + 1}"
    b = names[c["part_b"]] if c["part_b"] < len(names) else f"Bauteil {c['part_b'] + 1}"
    t = CONTACT_TYPE_LABELS.get(c.get("type"), c.get("type"))
    if c.get("type") == FRICTIONAL:
        t += f", μ = {float(c.get('mu', 0.2)):g}"
    if c.get("type") == NUR_WAERME:
        h = c.get("h_c")
        return (f"Wärmeübergang: {a} ↔ {b} – nur Wärme, "
                + ("ideal" if h in (None, "") else f"h_c = {round(UN.anzeige(float(h), 'H'), 6):g} W/(m²·K)"))
    if c.get("type", BONDED) != BONDED and (c.get("h_c") not in (None, "") or c.get("waerme", True) is False):
        t += f", {waerme_kontakt_text(c)}"        # TM3: nur zeigen, wenn vom Standard (Wärme ideal) abweichend
    return f"Kontakt: {a} ↔ {b} – {t}"

# Auswahllisten der Randbedingungen (Lager-/Lastdialog, Eigenschaften-Formular; Doku 11). Neue Einträge nur hinten
# anhängen – die Indizes werden in den Dialogen ausgewertet, der Solver wertet Teilstrings des Textes aus.

# Größenart (units.py) des Wertes je Lastart-Index von FORCE_TYPES – Eingabe/Anzeige in der gewählten Einheit (F16)
# LG2: „Remote-Kraft“ und „Starre Kopplung“ sind keine Menüeinträge mehr, sondern die Fernpunkt-Last (Index 8, starr
# oder nachgiebig); „Kraft Betrag + Richtung“ steht jetzt an Index 11. Alte Projekte laden über `bc_arten.migriere` (Rechenwege bleiben).
FORCE_ART = ("F", "F", "S", "M", "L", "L", "F", "F", "F", "F", "F", "F")
FORCE_TYPES = ["Kraft Normal (N)", "Kraft Vektor X,Y,Z (N)", "Druck (MPa)", "Drehmoment Vektor (Nm)",
               "Verschiebung Normal (mm)", "Verschiebung Vektor (mm)", "Schraubenvorspannung (N)",
               "Lagerlast Vektor X,Y,Z (N)", ART_TEXTE[Art.FERNPUNKT_LAST],
               "Punktlast Vektor X,Y,Z (N)", "Kantenlast Vektor X,Y,Z (N)",
               "Kraft Betrag + Richtung (N)"]
FORCE_VECTOR_IDX = (1, 3, 5, 7, 8, 9, 10)
FORCE_FERNLAST_IDX = 8                          # Fernpunkt-Last: Fläche an einen Punkt gekoppelt (starr/nachgiebig), Kraft + Moment am Punkt
FORCE_POINT_LIKE_IDX = (FORCE_FERNLAST_IDX,)    # brauchen Kraftangriffspunkt und Moment
FORCE_POINT_IDX = 9                             # am zuletzt angeklickten Punkt der Fläche (Roadmap I4.1)
FORCE_RICHTUNG_IDX = 11                        # VK1 (N13): Betrag + Richtung (A→B, Kante, x/y/z); gespeichert wird „Kraft Vektor“ (Index 1)
FORCE_EDGE_IDX = 10                             # auf der Kante der Fläche, die dem Klickpunkt am nächsten liegt
# Wärme-Randbedingungen (TM1, Doku 60 § 4.2): Auswahltexte = bc_arten.TEXTE; Größenart des Wertes je Eintrag (units.py)
WAERME_ARTEN = (Art.TEMP_FLAECHE, Art.KONVEKTION, Art.WAERMESTROM, Art.WAERMESTROMDICHTE, Art.STRAHLUNG)
WAERME_TYPES = [ART_TEXTE[a] for a in WAERME_ARTEN]
WAERME_ART = ("Tc", "H", "P", "Q", "Eps")
WAERME_KONV_IDX = 1
WAERME_STRAHL_IDX = 4                           # Strahlung (TM6): Wert = Emissionsgrad ε, zusätzlich Umgebungstemperatur T∞
# Richtwerte für den Emissionsgrad ε (Doku 60 § 4.7, TM6; Handbuchwerte bei Raumtemperatur): Text → ε
STRAHLUNG_RICHTWERTE = (("Metall blank, poliert, 0,05–0,1", 0.08), ("Metall roh, matt, 0,2–0,4", 0.3),
                        ("Metall oxidiert/angelaufen, 0,6–0,8", 0.7), ("Lack, eloxiert, Kunststoff, 0,85–0,95", 0.9))
# Richtwerte h_c (W/(m²·K)) für den Wärmeübergang an Kontakten (TM3/TM6): Text → h_c
KONTAKT_HC_RICHTWERTE = (("Metall auf Metall trocken, 2 000–10 000", 5000.0), ("mit Wärmeleitpaste, 10 000–50 000", 20000.0),
                         ("Luftspalt 0,1 mm, ≈ 260", 260.0))
# Richtwerte für die Konvektion (W/(m²·K), Doku 60 § 4.7): Text → h
KONVEKTION_RICHTWERTE = (("Luft frei (ruhend), 5–10", 7.5), ("Luft mit Gebläse, 25–100", 50.0), ("Wasser, 500–10 000", 2000.0))
SUPPORT_TYPES = ["Fest (XYZ gesperrt)", "Gleitend/Symmetrie (nur Normal gesperrt)", "Zylindrisch (radial/tangential/axial)",
                 "Elastisch gebettet (Bettung N/mm³)",                                # ab v4.1.4 (Doku 44 N3)
                 # Fernpunkt / Gelenk (RP1, LG2): Fläche starr oder nachgiebig an einen Punkt gekoppelt, sechs Freiheitsgrade
                 # einzeln gesperrt/frei/Wert; Vorlagen Kugelgelenk, Scharnier um Achse, frei wählen
                 ART_TEXTE[Art.FERNPUNKT]]
# „Scharnier/Pinned“ (H5, v4.1.16: wirkte wie Fest – Volumenelemente haben keine Drehfreiheitsgrade) ist seit v4.3.0 (A2,
# Entscheid) nicht mehr im Menü: alte Projekte laden es als „Fest“ (gleiche Rechnung, Meldung beim Laden,
# _apply_bc_to_selection), das Formular ordnet die früheren Texte „Fest“ zu. „Gelenk Punkt/Achse“ (v4.2.12) ist seit LG2 kein Menüeintrag
# mehr: ein Gelenk ist ein Fernpunkt mit Vorlage „Kugelgelenk“ bzw. „Scharnier um Achse“ (alte Projekte: bc_arten.migriere beim Laden).
SUPPORT_LEGACY_SUBTYPES = {"Scharnier/Pinned (XYZ gesperrt, Rot frei)": SUPPORT_TYPES[0],
                           "Scharnier/Pinned (wirkt wie Fest – kein Gelenk)": SUPPORT_TYPES[0]}
SUPPORT_CYL_IDX = SUPPORT_TYPES.index("Zylindrisch (radial/tangential/axial)")
SUPPORT_BED_IDX = SUPPORT_TYPES.index("Elastisch gebettet (Bettung N/mm³)")
SUPPORT_FERNPUNKT_IDX = SUPPORT_TYPES.index(ART_TEXTE[Art.FERNPUNKT])
SUPPORT_TOOLTIPS = {}
SUPPORT_TOOLTIPS[SUPPORT_FERNPUNKT_IDX] = ("Fernpunkt / Gelenk: Die Fläche wird an einen Punkt gekoppelt (auch außerhalb des Bauteils, z. B. Mitte einer\n"
                       "Welle). Vorlagen oben im Fenster: Kugelgelenk (Punkt fest, Drehung frei), Scharnier um Achse (Bolzen in einer\n"
                       "Bohrung: nur die Drehung um die Achse frei) oder frei wählen (je Richtung gesperrt, frei oder Wert). Alle sechs\n"
                       "gesperrt = Einspannung über eine starre Fläche. Punkt leer = Flächenschwerpunkt.\n"
                       "Anbindung starr (Fläche bleibt eben) oder nachgiebig (Fläche verformt sich, folgt dem Punkt im Mittel).")
CYL_LOCK_DEFAULT = ("radial", "axial")          # Welle im Lager: dreht frei

# Werkstoffliste (Dialog „Material“ und Bettung E/t im Lagerdialog): src/data/werkstoffe.json plus eigene Werkstoffe
# im Benutzerordner (src/materials.py); Typwerte, mit dem Datenblatt prüfen

MATERIAL_DB = bibliothek()

def apply_support_tooltips(combo):
    """Erklärende Kurztexte an die Einträge der Lagertyp-Auswahl (nur für SUPPORT_TYPES)."""
    for i, tip in SUPPORT_TOOLTIPS.items():
        if i < combo.count():
            combo.setItemData(i, tip, Qt.ToolTipRole)


def ue(wert, art, fmt=".4g"):
    """Interner Wert als Text mit Einheit des gewählten Systems: ue(1500, 'F', '.1f') → '1.5 kN' bzw. '1500.0 N'."""
    return f"{ZF.formatiere(UN.anzeige(float(wert), art), fmt)} {UN.einheit(art)}"      # BF3: Dezimalkomma, nie Exponent


def stellen_fmt(wert, fein):
    """UB2 (N140, wie N118): Formatierung einer Kraft (fein ".0f") oder Spannung (fein ".1f") in der Anzeigeeinheit – ab 10 wie `fein`,
    darunter 3 gültige Stellen („.3g“), damit 0,656 N nicht zu „1 N“ und 3,28 N nicht zu „3 N“ wird."""
    return fein if abs(UN.anzeige(float(wert), "F" if fein == ".0f" else "S")) >= 10 else ".3g"


def kontakt_kraft_text(fn, fr, fmt):
    """EX3 (Entscheid): Kontaktzeile Rapid und Exact – „Normalkraft (Summe) … · resultierende
    Kontaktkraft …“. fn = Summe der senkrecht auf die Fläche wirkenden Anteile, fr = Betrag der Vektorsumme (None: nur fn);
    fmt(Wert) → Text mit Einheit."""
    t = f"Normalkraft (Summe) {fmt(fn)}"
    try:
        if fr is not None and np.isfinite(float(fr)):
            t += f" · resultierende Kontaktkraft {fmt(float(fr))}"
    except (TypeError, ValueError):
        pass
    return t


def _eingabe_text(v, art, kurz=False):
    """Interner Wert → Text für ein Eingabefeld. Standardsystem: Darstellung wie bisher (str bzw. %g); sonst Zahl in
    der Anzeigeeinheit ohne Rundungsreste."""
    if UN.ist_standard() and UN.faktor(art) == 1.0:
        return f"{float(v):g}" if kurz else str(v)
    return UN.zahl_text(v, art)

def typ_anzeigename(text):
    """Auswahltext einer Lastart/Lagerart mit der Einheit des gewählten Systems. Der unveränderte Text bleibt der
    Schlüssel (Projektdatei, Solver); nur die Anzeige in den Auswahllisten ändert sich."""
    if text in ANZEIGE_NAMEN:                                  # LG2: kurzer Name für Fernpunkt / Gelenk und Fernpunkt-Last
        return ANZEIGE_NAMEN[text]
    if UN.ist_standard():
        return text
    for alt, art in (("(Nm)", "M"), ("(MPa)", "S"), ("(mm)", "L"), ("(N)", "F")):
        if text.endswith(alt):
            return text[: -len(alt)] + f"({UN.einheit(art)})"
    if text.endswith("Bettung N/mm³)"):
        return text[: -len("N/mm³)")] + f"{UN.einheit('C')})"
    return text


def fuelle_typ_combo(combo, schluessel):
    """Auswahlliste mit angezeigtem Namen (Einheit des Systems) und dem unveränderten Schlüssel als Daten."""
    for s in schluessel:
        combo.addItem(typ_anzeigename(s), s)
