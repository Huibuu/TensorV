"""Feste Kennungen der Randbedingungen (Paket A1, Doku 11 „Kennungen“).

Jede Randbedingung trägt `bc["art"]` (Wert aus `Art`, str-basiert, deutsche Werte). Der Auswahltext (`bc["subtype"]`) bleibt
als Anzeige- und Altfeld erhalten; die Kennung wird beim Anlegen aus ihm abgeleitet (`art_aus_text`) und mit dem Projekt
gespeichert. Alte Projekte ohne „art“ werden beim Laden über denselben Weg migriert.

`art_aus_text` bildet die Reihenfolge nach, in der `WarpSolver.solve` die Teilstrings des Textes heute abfragt (Doku 11,
Tabelle „Text → Kennung“). Eine Ausnahme ist begründet und dort vermerkt: „Scharnier/Pinned (… kein Gelenk)“.
Unbekannter Text → `BCArtFehler` mit dem Text (nie still ein Standardwert).
"""
from enum import Enum

import numpy as np

from src import units as UN


class BCArtFehler(ValueError):
    """Text einer Randbedingung gehört zu keiner bekannten Art."""


class Art(str, Enum):
    # Lager (type "support")
    FEST = "fest"                                    # alle Verschiebungen der Fläche gesperrt
    SCHARNIER = "scharnier"                          # „Scharnier/Pinned“: wirkt wie Fest (H5), kein Gelenk
    GLEITEND = "gleitend"                            # nur die Normale gesperrt (Symmetrie)
    ZYLINDER = "zylinder"                            # radial/tangential/axial wählbar (cyl_lock)
    ELASTISCH = "elastisch"                          # elastisch gebettet (Federn, keine Sperrung)
    GELENK_PUNKT = "gelenk_punkt"                    # Translation gesperrt, alle Drehungen frei
    GELENK_ACHSE = "gelenk_achse"                    # Translation gesperrt, Drehung um eine Achse frei
    FERNPUNKT = "fernpunkt"                          # RP1: Fläche starr an einen Punkt, 6 Freiheitsgrade einzeln (rp_gesperrt)
    # Vorgegebene Verschiebungen (type "displacement")
    VERSCHIEBUNG_NORMAL = "verschiebung_normal"
    VERSCHIEBUNG_VEKTOR = "verschiebung_vektor"
    VERSCHIEBUNGSFELD = "verschiebungsfeld"          # nur intern: Schnittrand des Submodells (u_field)
    # Lasten (type "force")
    KRAFT_NORMAL = "kraft_normal"
    KRAFT_VEKTOR = "kraft_vektor"
    DRUCK = "druck"
    MOMENT = "moment"                                # „Drehmoment Vektor“
    SCHRAUBE = "schraube"                            # Schraubenvorspannung
    LAGERLAST = "lagerlast"
    FERNLAST = "fernlast"                            # „Remote-Kraft“
    PUNKTLAST = "punktlast"
    KANTENLAST = "kantenlast"
    STARRE_KOPPLUNG = "starre_kopplung"
    # LG1 (§ 2.3): Kraft und Moment an einem Punkt, Fläche starr (= Starre Kopplung) oder nachgiebig (= Remote-Kraft)
    # angebunden (rp_kopplung); Rechenweg die bestehenden Zweige (rechenart)
    FERNPUNKT_LAST = "fernpunkt_last"
    # Global (type "gravity", nur während der Rechnung angehängt)
    SCHWERKRAFT = "schwerkraft"
    # Temperaturänderung je Bauteil (type "temperature", Wärmedehnung, Doku 47): Bauteilindex statt Flächen
    TEMPERATUR = "temperatur"
    # Wärme-Randbedingungen auf Flächen (type "thermal", Temperaturanalyse, Doku 60 § 4.2, Paket TM1)
    TEMP_FLAECHE = "temp_flaeche"                    # Temperatur auf Fläche (°C)
    KONVEKTION = "konvektion"                        # Wärmeübergang h (W/(m²·K)) an Umgebungstemperatur T∞ (°C)
    WAERMESTROM = "waermestrom"                      # Heizleistung auf die Fläche (W), gleichmäßig verteilt
    WAERMESTROMDICHTE = "waermestromdichte"          # Wärmestromdichte q (W/m²)
    STRAHLUNG = "strahlung"                          # Strahlung an die Umgebung: Emissionsgrad ε (0–1), Umgebung T∞ (°C), TM6


LAGERARTEN = frozenset({Art.FEST, Art.SCHARNIER, Art.GLEITEND, Art.ZYLINDER, Art.ELASTISCH, Art.GELENK_PUNKT,
                        Art.GELENK_ACHSE, Art.FERNPUNKT})
VERSCHIEBUNGSARTEN = frozenset({Art.VERSCHIEBUNG_NORMAL, Art.VERSCHIEBUNG_VEKTOR, Art.VERSCHIEBUNGSFELD})
LASTARTEN = frozenset({Art.KRAFT_NORMAL, Art.KRAFT_VEKTOR, Art.DRUCK, Art.MOMENT, Art.SCHRAUBE, Art.LAGERLAST,
                       Art.FERNLAST, Art.PUNKTLAST, Art.KANTENLAST, Art.STARRE_KOPPLUNG, Art.FERNPUNKT_LAST})
WAERMEARTEN = frozenset({Art.TEMP_FLAECHE, Art.KONVEKTION, Art.WAERMESTROM, Art.WAERMESTROMDICHTE, Art.STRAHLUNG})
LAGER_FEST = frozenset({Art.FEST, Art.SCHARNIER})             # alle Verschiebungen gesperrt (Solver: „Fest“/„Pinned“)
# Lager mit starr an einen Bezugspunkt gekoppelter Fläche (RBE2): Gelenk Punkt/Achse und Fernpunkt (RP1); Reaktion als
# Kraft und Moment im Bezugspunkt, nicht je Knoten
LAGER_GELENK = frozenset({Art.GELENK_PUNKT, Art.GELENK_ACHSE, Art.FERNPUNKT})
# Fernpunkt (RP1, Doku 59 N20): Reihenfolge der sechs Freiheitsgrade des Bezugspunkts in rp_gesperrt / rp_wert
FERNPUNKT_FHG = ("u_x", "u_y", "u_z", "Drehung x", "Drehung y", "Drehung z")


def fernpunkt_sperre(bc):
    """Fernpunkt: gesperrte Freiheitsgrade (6 bool, Reihenfolge FERNPUNKT_FHG) und vorgegebene Werte (6 Zahlen: mm, rad;
    nur für gesperrte Richtungen wirksam). Ohne Angabe alle gesperrt, Werte 0. Ungültige Angabe → ValueError mit Text."""
    g = bc.get("rp_gesperrt")
    g = [True] * 6 if g is None else list(g)
    if len(g) != 6 or not all(isinstance(x, (bool, int)) for x in g):
        raise ValueError(f"Fernpunkt „{bc.get('display') or bc.get('subtype')}“: „rp_gesperrt“ braucht sechs Ja/Nein-Angaben "
                         f"(u_x, u_y, u_z, Drehung x, y, z), nicht „{bc.get('rp_gesperrt')}“.")
    w = bc.get("rp_wert")
    w = [0.0] * 6 if w is None else list(w)
    if len(w) != 6:
        raise ValueError(f"Fernpunkt „{bc.get('display') or bc.get('subtype')}“: „rp_wert“ braucht sechs Zahlen.")
    try:
        w = [0.0 if x is None else float(x) for x in w]
    except (TypeError, ValueError):
        raise ValueError(f"Fernpunkt „{bc.get('display') or bc.get('subtype')}“: „rp_wert“ enthält keine Zahl.") from None
    if not all(x == x and abs(x) != float("inf") for x in w):
        raise ValueError(f"Fernpunkt „{bc.get('display') or bc.get('subtype')}“: „rp_wert“ ist nicht endlich.")
    g = [bool(x) for x in g]
    if not any(g):
        raise ValueError(f"Fernpunkt „{bc.get('display') or bc.get('subtype')}“: alle sechs Richtungen frei – das hält nichts. "
                         "Mindestens eine Richtung sperren.")
    return g, [w[i] if g[i] else 0.0 for i in range(6)]


def fernpunkt_mit_wert(bc):
    """GW2: Lager „Fernpunkt“ mit vorgegebener Bewegung (Weg oder Drehung ≠ 0 in einer gesperrten Richtung). Nur diese
    Werte folgen einem Faktor je Lastschritt (wie eine Wegvorgabe); die Sperrung selbst wirkt in allen Schritten."""
    if bc.get("type") != "support":
        return False
    try:
        if art_von_bc(bc) != Art.FERNPUNKT:
            return False
        _g, w = fernpunkt_sperre(bc)
    except ValueError:
        return False
    return any(x != 0.0 for x in w)


def fernpunkt_text(gesperrt, wert=None):
    """Kurztext der Sperrung für Baum und Bericht, z. B. „u x y z · Drehung z frei“."""
    w = list(wert) if wert is not None else [0.0] * 6
    teile = []
    for i, ach in enumerate("xyz"):
        if gesperrt[i]:
            teile.append(f"u{ach}" + (f"={w[i]:g} mm" if w[i] else ""))
    for i, ach in enumerate("xyz"):
        if gesperrt[3 + i]:
            teile.append(f"φ{ach}" + (f"={w[3 + i] * 180.0 / 3.141592653589793:g}°" if w[3 + i] else ""))
    return "gesperrt " + " ".join(teile) if teile else "alles frei"


# ------------------------------------------------------------------ LG1: gemeinsame Grenzen, Achsen, Migration
# Zylinder-Erkennung: EINE Grenze und EIN Maß für Rapid und Exact. Maß = Standardabweichung des Radius / mittlerer
# Radius (Rapid: Flächenstücke flächengewichtet, Exact: Netzknoten der Fläche). Bis v5.3.43: Rapid 5 % (dasselbe Maß), Exact
# 1 % auf (größter − kleinster Radius)/Radius – eine leicht unrunde Bohrung war in Exact „kein Zylinder“, in Rapid einer.
ZYLINDER_STREUUNG_MAX = 0.05


def radius_streuung(radien, gewichte=None):
    """Streuung des Radius (Standardabweichung / Mittelwert, gewichtet) – Maß der Zylinder-Erkennung (ZYLINDER_STREUUNG_MAX)."""
    r = np.asarray(radien, dtype=np.float64).ravel()
    w = None if gewichte is None else np.asarray(gewichte, dtype=np.float64).ravel()
    if not len(r):
        return float("inf")
    rm = float(np.average(r, weights=w))
    return float(np.sqrt(np.average((r - rm) ** 2, weights=w))) / max(abs(rm), 1e-30)


def zylinder_abweichung(punkte, normalen, x0, achse, gewichte=None):
    """Abweichung einer Fläche vom Zylinder um die Achse (x0, achse) – EIN Maß für Rapid und Exact (Grenze
    ZYLINDER_STREUUNG_MAX): größerer Wert aus Radiusstreuung (radius_streuung) und Normalenabweichung 1 − mittleres |n·e_r|
    (gewichtet). Die Normalen prüfen, ob die Fläche wirklich um diese Achse gekrümmt ist: vier getrennte Bohrungen auf einem
    Kreis (Prüfbaugruppe) haben fast gleichen Abstand zur Mitte (Streuung 1,2 %), ihre Normalen zeigen aber nicht zur
    Mitte (Abweichung ≈ 0,36). Rückgabe (Abweichung, mittlerer Radius)."""
    p = np.asarray(punkte, dtype=np.float64).reshape(-1, 3)
    n = np.asarray(normalen, dtype=np.float64).reshape(-1, 3)
    a = np.asarray(achse, dtype=np.float64).reshape(3)
    a = a / max(float(np.linalg.norm(a)), 1e-30)
    d = p - np.asarray(x0, dtype=np.float64).reshape(3)
    er = d - np.outer(d @ a, a)
    r = np.linalg.norm(er, axis=1)
    er = er / np.maximum(r, 1e-30)[:, None]
    nn = n / np.maximum(np.linalg.norm(n, axis=1), 1e-30)[:, None]
    w = None if gewichte is None else np.asarray(gewichte, dtype=np.float64).ravel()
    rm = float(np.average(r, weights=w)) if len(r) else 0.0
    abw_n = 1.0 - float(np.average(np.abs(np.einsum("ij,ij->i", nn, er)), weights=w)) if len(r) else float("inf")
    return max(radius_streuung(r, w), abw_n), rm


def achse_fehlt_text(name):
    """Meldung (Rapid und Exact gleich): Gelenk/Fernpunkt um die Achse einer Fläche, die kein Zylinder ist."""
    return (f"„{name}“: Die Drehachse soll aus der Fläche kommen, die Fläche ist aber kein Zylinder. Achse angeben "
            "(Richtung eintippen oder aus einer Bohrung, Kante oder zwei Punkten übernehmen).")


def lager_ohne_knoten_text(name):
    """Meldung: an der Lagerfläche liegt kein Rechenpunkt."""
    return (f"Lager „{name}“: An der gewählten Fläche liegt kein Rechenpunkt – Auflösung erhöhen oder Fläche prüfen.")


def achsen_aus_richtung(richtung, als=0):
    """Rechtwinkliges Achsensystem (3×3, Zeilen = Richtungen 1–3, Rechtssystem) mit `richtung` als Richtung `als` + 1
    (0, 1, 2). Die beiden anderen Richtungen stehen quer; liegt die Richtung auf einer Modellachse, sind auch sie Modellachsen."""
    a = np.asarray([float(c) for c in richtung], dtype=np.float64).reshape(3)
    n = float(np.linalg.norm(a))
    if not np.isfinite(n) or n < 1e-12:
        raise ValueError("Achse: Der Vektor hat die Länge 0 – es ist keine Richtung erkennbar.")
    a = a / n
    e = np.eye(3)[(int(np.argmax(np.abs(a))) + 1) % 3]      # Hilfsachse: die nächste Modellachse nach der größten Komponente
    b = e - a * float(a @ e)
    b /= np.linalg.norm(b)
    c = np.cross(a, b)
    zeilen = [a, b, c]
    return np.array([zeilen[(i - als) % 3] for i in range(3)])


def fernpunkt_achsen(bc):
    """Achsensystem des Fernpunkts (bc["rp_achsen"], 3×3, Zeilen = Richtungen 1–3 im Modellsystem; Standard Einheitsmatrix =
    x, y, z). Die sechs Freiheitsgrade (FERNPUNKT_FHG) beziehen sich auf diese Richtungen. Prüft Länge 1 und rechte Winkel
    (Toleranz 1e-6) und Rechtssystem → ValueError mit Text."""
    A = bc.get("rp_achsen")
    if A is None:
        return np.eye(3)
    name = bc.get("display") or bc.get("subtype") or "Fernpunkt"
    try:
        A = np.asarray(A, dtype=np.float64).reshape(3, 3)
    except (TypeError, ValueError):
        raise ValueError(f"„{name}“: „rp_achsen“ braucht drei Richtungen mit je drei Zahlen.") from None
    if not np.all(np.isfinite(A)):
        raise ValueError(f"„{name}“: „rp_achsen“ ist nicht endlich.")
    if float(np.abs(A @ A.T - np.eye(3)).max()) > 1e-6:
        raise ValueError(f"„{name}“: Die drei Richtungen des Fernpunkts müssen die Länge 1 haben und senkrecht "
                         "aufeinander stehen.")
    if float(np.linalg.det(A)) < 0.0:
        raise ValueError(f"„{name}“: Die drei Richtungen des Fernpunkts bilden ein Linkssystem – Richtung 3 umkehren.")
    return A


def rechenart(bc, art=None):
    """Art, nach der gerechnet wird (LG1): Fernpunkt-Last starr → Starre Kopplung, nachgiebig → Remote-Kraft (dieselben
    Zweige in Rapid und Exact, keine neue Mathematik). Alle anderen Arten unverändert."""
    art = art_von_bc(bc) if art is None else Art(art)
    if art == Art.FERNPUNKT_LAST:
        return Art.FERNLAST if bc.get("rp_kopplung") == "nachgiebig" else Art.STARRE_KOPPLUNG
    return art


# Gelenk → Fernpunkt (Freiheitsgrade u_x, u_y, u_z, Drehung 1, 2, 3): Punkt alle Drehungen frei, Achse nur Drehung 1
_GELENK_PUNKT_SPERRE = [True, True, True, False, False, False]
_GELENK_ACHSE_SPERRE = [True, True, True, False, True, True]
# Arten, die es im Menü nicht mehr gibt (LG2): sie laden und rechnen als Fernpunkt bzw. Fernpunkt-Last (`migriere`)
ALTE_ARTEN_FERNPUNKT = frozenset({Art.GELENK_PUNKT, Art.GELENK_ACHSE, Art.STARRE_KOPPLUNG, Art.FERNLAST})
ACHSE_AUS_ZYLINDER = "zylinder"           # bc["rp_achse_aus"]: Richtung 1 = Achse der Zylinderfläche, beim Rechnen bestimmt


def migriere(bc):
    """Neue Form einer Randbedingung (LG1): Kopie mit neuer Kennung, sonst bc selbst (unverändert).
    Gelenk Punkt → Fernpunkt (u gesperrt, Drehungen frei, starr); Gelenk Achse → Fernpunkt mit Achse: Richtung 1 =
    hinge_axis bzw. – ohne Angabe – die Achse der Zylinderfläche (rp_achse_aus = „zylinder“, beim Rechnen bestimmt; der
    Bezugspunkt liegt dann auf der Achse), nur Drehung 1 frei; Starre Kopplung → Fernpunkt-Last starr; Remote-Kraft →
    Fernpunkt-Last nachgiebig; Scharnier → Fest. Werte, Punkt, Lastfälle, Lastschritte und Schlüssel bleiben. Die alten
    Kennungen bleiben lesbar (Projekte, Rechnung)."""
    try:
        art = art_von_bc(bc)
    except (BCArtFehler, ValueError):
        return bc
    neu = None
    if art in (Art.GELENK_PUNKT, Art.GELENK_ACHSE):
        neu = dict(bc, art=Art.FERNPUNKT.value, rp_wert=[0.0] * 6)
        neu.pop("rp_kopplung", None)                       # Gelenk: immer starr
        if art == Art.GELENK_PUNKT:
            neu["rp_gesperrt"] = list(_GELENK_PUNKT_SPERRE)
            neu.pop("rp_achsen", None)
        else:
            neu["rp_gesperrt"] = list(_GELENK_ACHSE_SPERRE)
            ha = bc.get("hinge_axis")
            if ha is not None and len(ha):
                neu["rp_achsen"] = achsen_aus_richtung(ha, 0).tolist()
            else:
                neu["rp_achse_aus"] = ACHSE_AUS_ZYLINDER
        neu.pop("hinge_axis", None)
    elif art in (Art.STARRE_KOPPLUNG, Art.FERNLAST):
        neu = dict(bc, art=Art.FERNPUNKT_LAST.value)
        if art == Art.FERNLAST:
            neu["rp_kopplung"] = "nachgiebig"
        else:
            neu.pop("rp_kopplung", None)
    elif art == Art.SCHARNIER:
        neu = dict(bc, art=Art.FEST.value)
    if neu is None:
        return bc
    alt_text = bc.get("subtype")
    neu["subtype"] = TEXTE[Art(neu["art"])]
    if not bc.get("display") or bc.get("display") == alt_text:
        neu["display"] = neu["subtype"]
    return neu

# Zuordnung Kennung → Typ der Randbedingung (bc["type"])
_TYP = {**{a: "support" for a in LAGERARTEN}, **{a: "displacement" for a in VERSCHIEBUNGSARTEN},
        **{a: "force" for a in LASTARTEN}, Art.SCHWERKRAFT: "gravity", Art.TEMPERATUR: "temperature",
        **{a: "thermal" for a in WAERMEARTEN}}

# Auswahltext je Kennung (Schlüsseltext der Menüs, wie in FORCE_TYPES / SUPPORT_TYPES in main.py; Einheit des Standard-
# systems). Anzeige in anderen Einheitensystemen: `anzeige_text`. Verschiebungsfeld und Schwerkraft stehen nicht im Menü.
TEXTE = {
    Art.FEST: "Fest (XYZ gesperrt)",
    Art.GLEITEND: "Gleitend/Symmetrie (nur Normal gesperrt)",
    Art.SCHARNIER: "Scharnier/Pinned (wirkt wie Fest – kein Gelenk)",
    Art.ZYLINDER: "Zylindrisch (radial/tangential/axial)",
    Art.ELASTISCH: "Elastisch gebettet (Bettung N/mm³)",
    Art.GELENK_PUNKT: "Gelenk Punkt (Translation gesperrt, Drehung frei)",
    Art.GELENK_ACHSE: "Gelenk Achse (Translation gesperrt, Drehung um Achse frei)",
    Art.FERNPUNKT: "Fernpunkt (Verschiebung/Drehung je Richtung wählbar)",
    Art.KRAFT_NORMAL: "Kraft Normal (N)",
    Art.KRAFT_VEKTOR: "Kraft Vektor X,Y,Z (N)",
    Art.DRUCK: "Druck (MPa)",
    Art.MOMENT: "Drehmoment Vektor (Nm)",
    Art.VERSCHIEBUNG_NORMAL: "Verschiebung Normal (mm)",
    Art.VERSCHIEBUNG_VEKTOR: "Verschiebung Vektor (mm)",
    Art.SCHRAUBE: "Schraubenvorspannung (N)",
    Art.LAGERLAST: "Lagerlast Vektor X,Y,Z (N)",
    Art.FERNLAST: "Remote-Kraft Vektor X,Y,Z (N)",
    Art.PUNKTLAST: "Punktlast Vektor X,Y,Z (N)",
    Art.KANTENLAST: "Kantenlast Vektor X,Y,Z (N)",
    Art.STARRE_KOPPLUNG: "Starre Kopplung Vektor X,Y,Z (N)",
    Art.FERNPUNKT_LAST: "Fernpunkt-Last Vektor X,Y,Z (N)",
    Art.VERSCHIEBUNGSFELD: "Verschiebungsfeld (Grobrechnung)",
    Art.SCHWERKRAFT: "Schwerkraft",
    Art.TEMPERATUR: "Temperaturänderung ΔT (K)",
    Art.TEMP_FLAECHE: "Temperatur auf Fläche (°C)",
    Art.KONVEKTION: "Konvektion (h, Umgebungstemperatur)",
    Art.WAERMESTROM: "Heizleistung auf Fläche (W)",
    Art.WAERMESTROMDICHTE: "Wärmestromdichte (W/m²)",
    Art.STRAHLUNG: "Strahlung (Emissionsgrad, Umgebungstemperatur)",
}

# Kurze Namen in den Menüs (LG2); der lange Text oben bleibt Schlüssel (Projektdatei, Kennung, Solver)
ANZEIGE_NAMEN = {TEXTE[Art.FERNPUNKT]: "Fernpunkt / Gelenk", TEXTE[Art.FERNPUNKT_LAST]: "Fernpunkt-Last (Kraft, Moment an einem Punkt)",
                 # TB2 (N16): Wärmearten der Fläche in Alltagssprache (Schlüsseltext bleibt, Projektdateien und Tests unverändert)
                 TEXTE[Art.TEMP_FLAECHE]: "Fläche auf Temperatur halten (°C)",
                 TEXTE[Art.KONVEKTION]: "Wärmeabgabe an Luft/Wasser (Konvektion)",
                 TEXTE[Art.WAERMESTROM]: "Heizleistung auf der Fläche (W)",
                 TEXTE[Art.WAERMESTROMDICHTE]: "Wärmestrom auf der Fläche (W/m²)",
                 TEXTE[Art.STRAHLUNG]: "Wärmeabstrahlung (Emissionsgrad, Umgebungstemperatur)"}

# Reihenfolge der Abfragen: (Typ, Teilstring) → Art; die erste passende Zeile gilt. Entspricht der elif-Kette im Solver
# (Lager: gebettet → Gelenk → Fest/Pinned → Zylind → sonst gleitend; Lasten: Starre Kopplung → Schraubenvorspannung →
# Punkt-/Kantenlast → Remote → Lagerlast → Drehmoment → Druck → Normal → sonst Vektor; Verschiebung: Feld → Vektor/Normal).
# Zeile 1: Ausnahme von der Solver-Reihenfolge – der Text „Scharnier/Pinned (… kein Gelenk)“ enthält „Gelenk“ und läge
# im Solver heute vor „Pinned“ in der Gelenk-Abfrage (Doku 11, Fund A1); gemeint und dokumentiert ist: wirkt wie Fest.
_REGELN = (
    ("support", "Pinned", Art.SCHARNIER),
    ("support", "gebettet", Art.ELASTISCH),
    ("support", "Fernpunkt", Art.FERNPUNKT),
    ("support", "Gelenk Achse", Art.GELENK_ACHSE),
    ("support", "Gelenk", Art.GELENK_PUNKT),
    ("support", "Fest", Art.FEST),
    ("support", "Zylind", Art.ZYLINDER),
    ("support", "Gleitend", Art.GLEITEND),
    ("force", "Fernpunkt-Last", Art.FERNPUNKT_LAST),
    ("force", "Starre Kopplung", Art.STARRE_KOPPLUNG),
    ("force", "Schraubenvorspannung", Art.SCHRAUBE),
    ("force", "Punktlast", Art.PUNKTLAST),
    ("force", "Kantenlast", Art.KANTENLAST),
    ("force", "Remote", Art.FERNLAST),
    ("force", "Lagerlast", Art.LAGERLAST),
    ("force", "Drehmoment", Art.MOMENT),
    ("force", "Druck", Art.DRUCK),
    ("force", "Normal", Art.KRAFT_NORMAL),
    ("force", "Kraft Vektor", Art.KRAFT_VEKTOR),
    ("thermal", "Temperatur auf", Art.TEMP_FLAECHE),
    ("thermal", "Konvektion", Art.KONVEKTION),
    ("thermal", "Heizleistung", Art.WAERMESTROM),
    ("thermal", "Wärmestromdichte", Art.WAERMESTROMDICHTE),
    ("thermal", "Strahlung", Art.STRAHLUNG),
    ("displacement", "Verschiebungsfeld", Art.VERSCHIEBUNGSFELD),
    ("displacement", "Normal", Art.VERSCHIEBUNG_NORMAL),
    ("displacement", "Vektor", Art.VERSCHIEBUNG_VEKTOR),
)


def art_aus_text(typ, untertyp, load_point=None, load_edge=None):
    """Kennung aus Typ („support“, „force“, „displacement“, „gravity“) und Auswahltext. `load_point`/`load_edge`: ist eine
    Punkt- bzw. Kantenlast-Angabe gesetzt, gilt sie vor dem Text (der Solver prüft sie vor „Remote“). Unbekannt →
    BCArtFehler mit dem Text."""
    if typ == "gravity":
        return Art.SCHWERKRAFT
    if typ == "temperature":
        return Art.TEMPERATUR
    st = str(untertyp or "")
    if typ == "force":
        if load_point is not None:
            return Art.PUNKTLAST
        if load_edge is not None:
            return Art.KANTENLAST
    for t, teil, art in _REGELN:
        if t == typ and teil in st:
            return art
    raise BCArtFehler(f"Unbekannte Randbedingung: Typ „{typ}“, Text „{st}“ – keine feste Kennung zuordenbar.")


def art_von_bc(bc):
    """Kennung einer Randbedingung (dict): `bc["art"]`, sonst aus Typ und Text abgeleitet (alte Projekte)."""
    a = bc.get("art")
    if a is not None:
        return Art(a)
    return art_aus_text(bc.get("type"), bc.get("subtype"), bc.get("load_point"), bc.get("load_edge"))


def flaechen_teile(bc, hashes=None):
    """XE1 (TM3-Rest): Bauteil je Flächen-Hash einer gespeicherten Randbedingung („face_parts“, ab v5.3.57) als Liste gleich
    lang wie die Hashes; ohne Angabe (ältere Projekte) oder bei Längenfehler je Hash None (= Bauteil unbekannt).
    Deckungsgleiche Flächen zweier Bauteile haben denselben Hash – nur so landet die Randbedingung am richtigen Bauteil."""
    hs = list(bc.get("hashes") or []) if hashes is None else list(hashes)
    fp = bc.get("face_parts")
    if isinstance(fp, (list, tuple)) and len(fp) == len(hs):
        try:
            return [None if p is None else int(p) for p in fp]
        except (TypeError, ValueError):
            pass
    return [None] * len(hs)


def typ_von_art(art):
    """Typ der Randbedingung (bc["type"]) zur Kennung."""
    return _TYP[Art(art)]


def anzeige_text(art, einheiten=True):
    """Auswahltext zur Kennung; Einheit in Klammern im gewählten Einheitensystem (units.py), wie die Menüs der Oberfläche.
    einheiten=False: Schlüsseltext im Standardsystem (mm, N, MPa, Nm)."""
    text = TEXTE[Art(art)]
    if not einheiten:
        return text
    if text in ANZEIGE_NAMEN:
        return ANZEIGE_NAMEN[text]
    if UN.ist_standard():
        return text
    for alt, grösse in (("(Nm)", "M"), ("(MPa)", "S"), ("(mm)", "L"), ("(N)", "F")):
        if text.endswith(alt):
            return text[: -len(alt)] + f"({UN.einheit(grösse)})"
    if text.endswith("Bettung N/mm³)"):
        return text[: -len("N/mm³)")] + f"{UN.einheit('C')})"
    return text


# ---------------------------------------------------------------------------------------------- Temperatur (W1, Doku 47)
# Temperaturänderung ΔT (K) gegenüber dem spannungsfreien Zustand, je Bauteil: {"type": "temperature", "art": TEMPERATUR,
# "value": ΔT, "part_idx": Bauteilindex oder None (= alle Bauteile), "key", "subtype", "display"}; keine Flächen.
# Lastfälle wie ein Lager (Kästchen): "load_cases" = {"1": 1/0, …}; ohne Tabelle in allen Lastfällen. Mehrere Angaben für
# dasselbe Bauteil im selben Lastfall addieren sich.
TEMPERATUR_FELDER = ("type", "art", "subtype", "value", "part_idx", "key", "display", "active", "load_cases", "schritte")


def temperatur_bc(bauteil, dT, key=None, lastfaelle=None):
    """Randbedingung „Temperaturänderung“ für ein Bauteil (Index, None = alle Bauteile), ΔT in K."""
    dT = float(dT)
    p = None if bauteil is None else int(bauteil)
    wo = "alle Bauteile" if p is None else f"Bauteil {p + 1}"
    bc = {"type": "temperature", "art": Art.TEMPERATUR, "subtype": TEXTE[Art.TEMPERATUR], "value": dT, "part_idx": p,
          "key": key or f"temperatur_{'alle' if p is None else p}", "display": f"ΔT = {dT:g} K ({wo})", "active": True}
    if lastfaelle:
        bc["load_cases"] = {str(int(k)): float(v) for k, v in dict(lastfaelle).items()}
    return bc


def temperatur_speichern(bc):
    """JSON-fähiges Dict einer Temperatur-Randbedingung (für die Projektdatei)."""
    out = {k: bc[k] for k in TEMPERATUR_FELDER if bc.get(k) is not None}
    out["art"] = Art.TEMPERATUR.value
    return out


def temperatur_laden(daten):
    """Temperatur-Randbedingung aus der Projektdatei (Gegenstück zu temperatur_speichern)."""
    bc = temperatur_bc(daten.get("part_idx"), daten.get("value", 0.0), key=daten.get("key"),
                       lastfaelle=daten.get("load_cases"))
    if daten.get("display"):
        bc["display"] = daten["display"]
    if daten.get("schritte") is not None:                   # Faktor je Lastschritt (L2a, Doku 48)
        bc["schritte"] = {str(k): float(v) for k, v in dict(daten["schritte"]).items()}
    bc["active"] = bool(daten.get("active", True))
    return bc


# ---------------------------------------------------------------------------------------------- Lastschritte (L2a, Doku 48)
# Schritte k = 1…N einer Rechnung (Doku 48 § 3): Schraube bc["schritt"] = Anziehschritt (Standard 1), danach eingefroren;
# Lasten, vorgegebene Verschiebungen, Schwerkraft und Temperaturänderung bc["schritte"] = {"k": Faktor} (Wert × Faktor
# im Schritt k; fehlt ein Schritt in der Angabe → 0). Ohne Angabe: 0 in den Schritten vor dem letzten, 1 im letzten.
# Lager wirken in allen Schritten (keine Angabe erlaubt). N = größter vorkommender Schritt; ohne Angaben N = 1.
class SchrittFehler(ValueError):
    """Ungültige Angabe zu den Lastschritten einer Randbedingung."""


def _schritt_name(bc):
    return f"Randbedingung „{bc.get('display') or bc.get('subtype') or bc.get('type')}“"


def _schritt_nummer(wert, bc, was):
    """Schrittnummer als Ganzzahl ≥ 1 (auch „2“ oder 2.0), sonst SchrittFehler."""
    try:
        f = float(wert)
    except (TypeError, ValueError):
        raise SchrittFehler(f"{_schritt_name(bc)}: {was} „{wert}“ ist keine Zahl – erlaubt sind ganze Zahlen ≥ 1.")
    if not (f == f and f >= 1 and f == int(f)):
        raise SchrittFehler(f"{_schritt_name(bc)}: {was} „{wert}“ ist keine ganze Zahl ≥ 1.")
    return int(f)


def _darf_schritte(bc):
    """Lasten (außer Schraube), vorgegebene Verschiebungen, Schwerkraft, Temperatur, Wärme-Randbedingungen: Faktor je Schritt
    erlaubt."""
    typ = bc.get("type")
    if typ in ("gravity", "temperature", "displacement", "thermal"):
        return True
    if typ == "support":                                 # GW2: vorgegebene Bewegung am Fernpunkt (Drehung, Weg)
        return fernpunkt_mit_wert(bc)
    return typ == "force" and art_von_bc(bc) != Art.SCHRAUBE


def anziehschritt(bc):
    """Anziehschritt einer Schraube (bc["schritt"], Standard 1)."""
    return _schritt_nummer(bc.get("schritt", 1), bc, "Anziehschritt")


def schritt_faktoren(bc):
    """Faktoren je Schritt {k: Faktor} einer Last (bc["schritte"]) oder None (keine Angabe). Prüft Schlüssel (ganze Zahl
    ≥ 1) und Faktoren (endliche Zahl)."""
    tab = bc.get("schritte")
    if tab is None:
        return None
    if not isinstance(tab, dict):
        raise SchrittFehler(f"{_schritt_name(bc)}: „schritte“ muss eine Zuordnung Schritt → Faktor sein, nicht „{tab}“.")
    out = {}
    for k, v in tab.items():
        n = _schritt_nummer(k, bc, "Schritt")
        if isinstance(v, dict):                          # RK1 (R5): {"faktor": f, "frei": [x, y, z]} (Wegvorgabe)
            if v.get("frei") is not None and bc.get("type") != "displacement":
                raise SchrittFehler(f"{_schritt_name(bc)}: „frei“ gibt es nur bei vorgegebenen Verschiebungen.")
            _frei_maske(v.get("frei"), bc, n)
            v = v.get("faktor", 0.0)
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise SchrittFehler(f"{_schritt_name(bc)}: Faktor „{v}“ für Schritt {n} ist keine Zahl.")
        if f != f or f in (float("inf"), float("-inf")):
            raise SchrittFehler(f"{_schritt_name(bc)}: Faktor „{v}“ für Schritt {n} ist nicht endlich.")
        out[n] = f
    return out


def pruefe_schritte(bc):
    """Angaben einer Randbedingung prüfen; unbekannte Kombination (z. B. „schritt“ an einer Last, Angaben an einem Lager)
    → SchrittFehler mit Text."""
    hat_schritt, hat_schritte = bc.get("schritt") is not None, bc.get("schritte") is not None
    if not (hat_schritt or hat_schritte):
        return
    typ = bc.get("type")
    if typ == "support" and not fernpunkt_mit_wert(bc):
        raise SchrittFehler(f"{_schritt_name(bc)}: Lager wirken in allen Lastschritten – „schritt“/„schritte“ gibt es nur "
                            "beim Fernpunkt mit vorgegebener Bewegung (Weg oder Drehung ≠ 0).")
    if typ == "force" and art_von_bc(bc) == Art.SCHRAUBE:
        if hat_schritte:
            raise SchrittFehler(f"{_schritt_name(bc)}: eine Schraube hat einen Anziehschritt („schritt“), keine Faktoren "
                                "je Schritt („schritte“).")
        anziehschritt(bc)
        return
    if not _darf_schritte(bc):
        raise SchrittFehler(f"{_schritt_name(bc)}: Typ „{typ}“ kennt keine Lastschritte.")
    if hat_schritt:
        raise SchrittFehler(f"{_schritt_name(bc)}: „schritt“ (Anziehschritt) gibt es nur bei der Schraubenvorspannung – "
                            "für Lasten „schritte“ = {Schritt: Faktor} angeben.")
    schritt_faktoren(bc)


def _hat_wert(bc):
    """Last mit Wirkung: Wert ungleich 0 (Zahl oder eine Komponente ≠ 0; Verschiebungsfeld, Schwerkraft, Temperatur ≠ 0)."""
    if bc.get("type") == "displacement" and callable(bc.get("u_field")):
        return True
    if bc.get("type") == "support":                      # GW2: Fernpunkt – Wert steht in rp_wert
        return fernpunkt_mit_wert(bc)
    v = bc.get("value")
    if isinstance(v, (list, tuple)):
        return any(c is not None and float(c) != 0.0 for c in v)
    try:
        return float(v) != 0.0
    except (TypeError, ValueError):
        return True                                      # unklar → als Last zählen (Prüfung im Solver)


def _frei_maske(frei, bc, n):
    """„frei“ je Richtung (x, y, z) einer Wegvorgabe im Schritt n prüfen → bool-Array (3,) oder None."""
    if frei is None:
        return None
    try:
        m = [bool(c) for c in frei]
    except TypeError:
        m = []
    if len(m) != 3 or not all(isinstance(c, bool) for c in frei):
        raise SchrittFehler(f"{_schritt_name(bc)}: „frei“ für Schritt {n} muss drei Ja/Nein-Angaben (x, y, z) haben, "
                            f"nicht „{frei}“.")
    return m


def schritt_frei(bc, k):
    """Richtungen (x, y, z), in denen eine vorgegebene Verschiebung im Schritt k NICHT wirkt (RK1): Angabe
    bc["schritte"][k] = {"faktor": f, "frei": [bool, bool, bool]}. Rückgabe Liste von drei bool oder None (nichts frei)."""
    tab = bc.get("schritte")
    if bc.get("type") != "displacement" or not isinstance(tab, dict):
        return None
    for key, v in tab.items():
        if isinstance(v, dict) and _schritt_nummer(key, bc, "Schritt") == int(k):
            m = _frei_maske(v.get("frei"), bc, int(k))
            return m if m and any(m) else None
    return None


def schrittzahl(bcs):
    """Zahl der Lastschritte N: größter Anziehschritt bzw. größter Schritt in einer Faktorangabe. Gibt es Schrauben und
    Lasten ohne Faktorangabe (Standard: Last im letzten Schritt), folgt der letzte Schritt dem letzten Anziehschritt
    (Schraube mit Betriebslast ohne jede Eingabe: Schritt 1 Anziehen, Schritt 2 Last, Doku 48 § 3.2). Ohne Schraube und
    ohne Angaben N = 1. Prüft alle Angaben (pruefe_schritte)."""
    n, n_schraube, last_ohne = 1, 0, False
    for bc in bcs:
        pruefe_schritte(bc)
        if bc.get("type") == "force" and art_von_bc(bc) == Art.SCHRAUBE:
            n_schraube = max(n_schraube, anziehschritt(bc))
        elif _darf_schritte(bc):
            tab = schritt_faktoren(bc)
            if tab:
                n = max(n, max(tab))
            elif tab is None and _hat_wert(bc):
                last_ohne = True
    n = max(n, n_schraube)
    if n_schraube and last_ohne:
        n = max(n, n_schraube + 1)
    return n


def schritt_faktor(bc, k, n):
    """Faktor der Last bc im Schritt k von n: Angabe aus bc["schritte"] (fehlender Schritt → 0), ohne Angabe 0 vor dem
    letzten und 1 im letzten Schritt."""
    tab = schritt_faktoren(bc)
    if tab is None:
        return 1.0 if k == n else 0.0
    return float(tab.get(int(k), 0.0))


def einzelfaktor_eingerechnet(bc):
    """LS1 (Runde P): Bei N = 1 Schritt zählt der Faktor aus bc["schritte"] als Teil des Wertes (Wert × Faktor), damit
    Lastschrittfenster, Baum, Eigenschaftsfeld und Rechnung dieselbe Zahl meinen. Rückgabe: (neuer Wert, neue Tabelle
    mit Faktor 1; „frei“-Angaben bleiben) oder None, wenn nichts zu tun ist (keine Angabe, Faktor 1, mehrere Schritte,
    Schraube, Verschiebungsfeld, Lager). Liste: je Komponente, None = frei bleibt."""
    if bc.get("type") == "support" or not _darf_schritte(bc) or callable(bc.get("u_field")):
        return None
    tab = schritt_faktoren(bc)
    if not tab or set(tab) - {1}:
        return None
    f = float(tab[1])
    if f == 1.0:
        return None
    v = bc.get("value")
    if isinstance(v, (list, tuple)):
        neu = [None if c is None else float(f"{float(c) * f:.12g}") for c in v]   # ohne Rechenrest (110 statt 110,00000000000001)
    else:
        try:
            neu = float(f"{float(v) * f:.12g}")
        except (TypeError, ValueError):
            return None
    roh = next(w for k, w in bc["schritte"].items() if int(k) == 1)
    return neu, {"1": dict(roh, faktor=1.0) if isinstance(roh, dict) else 1.0}


def mit_einzelfaktor(bc):
    """Kopie von bc mit eingerechnetem Faktor bei N = 1 (siehe einzelfaktor_eingerechnet), sonst bc selbst. Das
    Programm schreibt den Wert schon beim „Übernehmen“ ins Feld `value`; das hier fängt Projekte und Skripte ab, die
    Wert und Faktor getrennt führen."""
    fp = fernpunkt_einzelfaktor(bc)
    if fp is not None:
        return fp
    r = einzelfaktor_eingerechnet(bc)
    return bc if r is None else dict(bc, value=r[0], schritte=r[1])


def fernpunkt_einzelfaktor(bc):
    """GW2: Fernpunkt mit vorgegebener Bewegung und nur Schritt 1 mit Faktor ≠ 1 → Kopie mit rp_wert × Faktor, ohne
    „schritte“ (Rapid und Exact rechnen dann dieselbe Bewegung wie im Baum); sonst None."""
    if not fernpunkt_mit_wert(bc):
        return None
    tab = schritt_faktoren(bc)
    if not tab or set(tab) - {1} or float(tab[1]) == 1.0:
        return None
    f = float(tab[1])
    neu = {k: v for k, v in bc.items() if k != "schritte"}
    neu["rp_wert"] = [None if w is None else float(f"{float(w) * f:.12g}") for w in (bc.get("rp_wert") or [0.0] * 6)]
    return neu
