"""Datenmodell „Auftrag“ der Exact-Rechnung (PR1, Doku 51 § 2–3).

Ein Auftrag beschreibt eine Rechnung vollständig und ohne Bezug auf Qt, Gmsh oder den GPU-Solver: Bauteile (B-Rep-Datei,
Werkstoff einschließlich späterer Nichtlinearität), Flächen (Programm-Flächennummer ↔ Netzgruppe), Randbedingungen mit
ihrer festen Kennung `bc["art"]` (src/bc_arten.py), Kontaktpaare, Schrauben, Lastfälle, Lastschritte, Netzvorgaben,
Ausgabewünsche und Rechnungssteuerung. Er wird als JSON gespeichert (`speichern`/`laden`) – im Arbeitsordner jeder
Rechnung (Fehlersuche) und später im Projekt.

Einheiten wie im Programm: mm, N, MPa, Nm (Moment), g/cm³ (Dichte), m/s² (Schwerkraft), K (ΔT). Umrechnung in das
CalculiX-System (mm, N, MPa, t/mm³, mm/s²) erst in inp_schreiben.py.

Werte je Lastfall und Schritt folgen genau den Regeln des Rapid-Modus: Lastfalltabelle `load_cases`/`load_case`
(src/ui/load_case_table.py) und Faktoren je Lastschritt `schritte`/`schritt` (src/bc_arten.py, Doku 48 § 3.2). Eine
Randbedingung des Auftrags lässt sich dafür mit `als_bc()` wieder in die Form des Programms bringen.
"""
import copy
import dataclasses
import json
import math
from dataclasses import dataclass, field

from src.bc_arten import Art, BCArtFehler, LAGERARTEN, WAERMEARTEN, art_aus_text, schrittzahl, typ_von_art

FORMAT_VERSION = 1
EINHEITEN = "mm, N, MPa, Nm, g/cm³, m/s², K"


class AuftragFehler(ValueError):
    """Auftrag unvollständig oder widersprüchlich (Text für den Anwender)."""


# ---------------------------------------------------------------------------------------------- Übersetzungstabelle
# bc["art"] → CalculiX: Status „uebersetzt“ (Karte festgelegt, Paket der Umsetzung), „spaeter“ (braucht ein späteres Paket
# oder einen Baustein, der noch fehlt), „nicht_moeglich“ (kein sinnvolles Gegenstück). Doku 51 § 4.1. Paket „PR1“ = schon im
# Gerüst von inp_schreiben.py geschrieben und geprüft (test_praezise).
UEBERSETZT, SPAETER, NICHT_MOEGLICH = "uebersetzt", "spaeter", "nicht_moeglich"

UEBERSETZUNG = {
    Art.FEST: (UEBERSETZT, "PR1", "*BOUNDARY <Knotengruppe>, 1, 3, 0",
               "alle Verschiebungen der Flächenknoten gesperrt"),
    Art.SCHARNIER: (UEBERSETZT, "PR1", "*BOUNDARY <Knotengruppe>, 1, 3, 0",
                    "Altprojekte: „Scharnier/Pinned“ wirkt wie Fest (Doku 11)"),
    Art.GLEITEND: (UEBERSETZT, "PR1/PR2", "je Knoten n·u = 0: achsparallel *BOUNDARY, sonst *EQUATION (eben: Normale der "
                   "Fläche, gekrümmt: Knotennormale); mehrere Lager an einem Knoten in Stufenform",
                   "nur die Normale gesperrt (PR2: Gleichungen statt *TRANSFORM, auch an Kanten zweier schräger Flächen)"),
    Art.ZYLINDER: (UEBERSETZT, "PR2", "*EQUATION je Knoten in Richtung radial / tangential / axial je cyl_lock (Achse aus "
                   "den Netzknoten angepasst)", "Richtungen wie im Rapid-Modus (radial + axial: Welle dreht frei)"),
    Art.ELASTISCH: (UEBERSETZT, "PR2", "*ELEMENT, TYPE=SPRING1 je Flächenknoten + *SPRING (k = Bettung · Knotenfläche, "
                    "Freiheitsgrade 1–3)", "wie Rapid-Modus: Federn in allen drei Richtungen, keine Sperrung; Knoten mit "
                    "gleicher Steifigkeit in Gruppen (eine *SPRING-Karte je Gruppe)"),
    Art.GELENK_PUNKT: (UEBERSETZT, "PR2", "*RIGID BODY, NSET=<Fläche>, REF NODE=r, ROT NODE=d; *BOUNDARY r, 1, 3",
                       "starre Fläche (RBE2 wie Rapid-Modus), Translation im Bezugspunkt gesperrt, Drehungen frei"),
    Art.GELENK_ACHSE: (UEBERSETZT, "PR2", "*RIGID BODY wie Gelenk Punkt; Drehknoten: Drehungen quer zur Achse gesperrt "
                       "(achsparallel direkt, schräg über *TRANSFORM am Drehknoten)", "Drehung nur um die Achse frei"),
    Art.FERNPUNKT: (UEBERSETZT, "RP1", "*RIGID BODY wie Gelenk Punkt; je gesperrtem Freiheitsgrad *BOUNDARY am Bezugsknoten "
                    "(u_x, u_y, u_z) bzw. am Drehknoten (Drehung x, y, z), Wert × Faktor des Schritts",
                    "sechs Freiheitsgrade des Bezugspunkts einzeln gesperrt/frei (wie Rapid-Modus)"),
    Art.VERSCHIEBUNG_NORMAL: (UEBERSETZT, "PR2", "achsparallel: *BOUNDARY = −Wert; sonst *EQUATION n·u + Wert·u_H = 0 mit "
                              "Hilfsknoten H (Freiheitsgrad 1 = Faktor des Schritts)",
                              "positiv = in das Bauteil hinein (wie Rapid-Modus)"),
    Art.VERSCHIEBUNG_VEKTOR: (UEBERSETZT, "PR1", "*BOUNDARY <Knotengruppe>, k, k, Wert je vorgegebener Komponente",
                              "Komponente None = frei"),
    Art.VERSCHIEBUNGSFELD: (SPAETER, "–", "*BOUNDARY je Knoten mit u(x)",
                            "nur intern im Submodell des Rapid-Modus (Funktion u(x), nicht im Projekt gespeichert); ein "
                            "Submodell der Exact-Rechnung ist nicht geplant"),
    Art.KRAFT_NORMAL: (UEBERSETZT, "PR1/PR2", "eben: *CLOAD (konsistente Knotenkräfte von F·(−n)/A); gekrümmt: *DLOAD Pk "
                       "mit p = F/A", "wie Rapid-Modus eben/gekrümmt; eben im Gerüst (PR1), gekrümmt in PR2"),
    Art.KRAFT_VEKTOR: (UEBERSETZT, "PR1", "*CLOAD, konsistente Knotenkräfte der gleichmäßigen Flächenlast F/A (Tri6, "
                       "6-Punkt-Gauß)", "Resultierende exakt F"),
    Art.DRUCK: (UEBERSETZT, "PR1", "*DLOAD <Element>, P<Seite>, p", "positiv drückt auf die Fläche; folgt der Fläche bei "
                "großen Verformungen"),
    Art.MOMENT: (UEBERSETZT, "PR2", "*CLOAD aus t(x) = α × (x − c), α = I⁻¹·M (statisch gleichwertig wie Rapid-Modus)",
                 "Moment in Nm → N·mm"),
    Art.SCHRAUBE: (UEBERSETZT, "PR6", "*PRE-TENSION SECTION (Schnittfläche quer im Schaft, Gmsh fragment) + *CLOAD am "
                   "Vorspannknoten im Anziehschritt, danach *BOUNDARY, FIXED", "Kraft im Anziehschritt genau F, danach "
                   "Verkürzung festgehalten (wie Rapid-Modus, Doku 48 § 3.2); Verbund gemeinsam vernetzt, kein *TIE"),
    Art.LAGERLAST: (UEBERSETZT, "PR2", "*CLOAD aus p(θ) = p₀ cos θ auf der belasteten Hälfte",
                    "Resultierende exakt F (wie Rapid-Modus)"),
    Art.FERNLAST: (UEBERSETZT, "PR2", "*CLOAD aus t(x) = F/A + α × (x − c) (RBE3-artig, wie Rapid-Modus)",
                   "Resultierende und Moment um remote_point exakt"),
    Art.PUNKTLAST: (UEBERSETZT, "PR2", "*CLOAD gleichmäßig auf die Flächenstücke im Umkreis r um load_point",
                    "Umkreis im Rapid-Modus 2,5 Voxel; hier fester Radius aus der örtlichen Netzgröße (Hinweis)"),
    Art.KANTENLAST: (UEBERSETZT, "PR2", "*CLOAD gleichmäßig auf die Flächenstücke im Abstand r von load_edge",
                     "wie Punktlast"),
    Art.STARRE_KOPPLUNG: (UEBERSETZT, "PR2", "*RIGID BODY, REF NODE=r, ROT NODE=d; *CLOAD F an r, Moment an d",
                          "RBE2 wie Rapid-Modus"),
    Art.FERNPUNKT_LAST: (UEBERSETZT, "LG1", "starr: wie Starre Kopplung (*RIGID BODY, *CLOAD an r und d); nachgiebig: wie "
                         "Remote-Kraft (*CLOAD aus t(x) = F/A + α × (x − c))",
                         "Kraft und Moment am Punkt, Anbindung starr oder nachgiebig (rp_kopplung), wie Rapid-Modus"),
    Art.SCHWERKRAFT: (UEBERSETZT, "PR1", "*DLOAD, <Elementgruppe>, GRAV, |g|, gx, gy, gz (*DENSITY ρ·10⁻⁹ t/mm³)",
                      "g in m/s² → mm/s²"),
    Art.TEMPERATUR: (UEBERSETZT, "PR1", "*INITIAL CONDITIONS, TYPE=TEMPERATURE (0); je Schritt *TEMPERATURE "
                     "<Knotengruppe des Bauteils>, ΔT; *EXPANSION α", "Bezug: spannungsfrei bei ΔT = 0 (wie Rapid-Modus)"),
    # Wärme (TM2, Doku 60 § 2.1): eigener ccx-Lauf *HEAT TRANSFER, STEADY STATE vor der Mechanik (praezise/waerme.py)
    Art.TEMP_FLAECHE: (UEBERSETZT, "TM2", "*BOUNDARY <Knoten der Fläche>, 11, 11, T (Wärmerechnung)",
                       "Temperatur der Fläche fest; Wärmestrom über die Fläche aus *NODE PRINT RFL"),
    Art.KONVEKTION: (UEBERSETZT, "TM2", "*FILM <Element>, F<Seite>, T∞, h·10⁻³ (Wärmerechnung)",
                     "Wärmeübergang an die Umgebung, h in W/(m²·K) → mW/(mm²·K)"),
    Art.WAERMESTROM: (UEBERSETZT, "TM2", "*DFLUX <Element>, S<Seite>, P/A (Wärmerechnung)",
                      "Heizleistung gleichmäßig auf die Fläche verteilt"),
    Art.WAERMESTROMDICHTE: (UEBERSETZT, "TM2", "*DFLUX <Element>, S<Seite>, q·10⁻³ (Wärmerechnung)",
                            "Wärmestromdichte W/m² → mW/mm²"),
    Art.STRAHLUNG: (UEBERSETZT, "TM6", "*RADIATE <Element>, R<Seite>CR, T∞, ε (Wärmerechnung); *PHYSICAL CONSTANTS, "
                    "ABSOLUTE ZERO=-273.15, STEFAN BOLTZMANN=5.670e-11", "Strahlung an die Umgebung, absolute Temperatur (K)"),
}

# Kontaktarten des Programms (src/physics/contact.py) → CalculiX (Doku 51 § 4.2)
KONTAKT_UEBERSETZUNG = {
    "bonded": (UEBERSETZT, "PR2", "gemeinsames Netz der Fuge (Gmsh fragment), kein *TIE; KT2: mit gewählten Flächen *TIE "
               "nur auf diesen Flächen (getrennte Netze)",
               "PR0: *TIE mit Vorspannschnitt widersprüchlich → gemeinsam vernetzen; Flächen müssen aufeinanderliegen"),
    "no_separation": (UEBERSETZT, "PR6", "*CONTACT PAIR, TYPE=SURFACE TO SURFACE + *SURFACE BEHAVIOR, "
                      "PRESSURE-OVERCLOSURE=TIED, *FRICTION mit sehr kleiner Haftsteifigkeit (CalculiX verlangt eine)",
                      "kein Abheben, Gleiten nahezu frei (Schubsteifigkeit K·10⁻⁵, Doku 51 § 10)"),
    "frictionless": (UEBERSETZT, "PR6", "*CONTACT PAIR, TYPE=SURFACE TO SURFACE + PRESSURE-OVERCLOSURE=LINEAR (K aus E "
                     "und Elementgröße)", "Abheben, großes Gleiten; Steifigkeit automatisch (Doku 51 § 10)"),
    "frictional": (UEBERSETZT, "PR6", "wie reibungsfrei + *FRICTION μ, Haftsteifigkeit K/10",
                   "Haften/Gleiten, Abheben, großes Gleiten, Lastschritte (PR4)"),
    # TM3: nur in der Wärmerechnung (eigener Lauf), keine mechanische Wirkung
    "thermal": (UEBERSETZT, "TM3", "*CONTACT PAIR + *GAP CONDUCTANCE h_c (endlich) bzw. *TIE (ideal), ADJUST/POSITION "
                "TOLERANCE = Suchabstand (Wärmerechnung)", "Wärmeübergang zwischen frei gewählten Flächen, ohne Mechanik"),
}
NUR_WAERME = "thermal"                         # = physics.contact.NUR_WAERME (ohne Warp-Import)

# Werkstoffverhalten (WD1 legt die Daten fest; die Karten stehen in inp_schreiben.py)
VERHALTEN = ("linear", "elastisch_plastisch", "hyperelastisch")
HYPER_MODELLE = ("neo_hooke", "mooney_rivlin", "yeoh", "ogden")


def uebersetzung(art):
    """(Status, Paket, CalculiX-Karte, Grund) zur Kennung."""
    return UEBERSETZUNG[Art(art)]


def uebersetzbar_zahl():
    """(Zahl übersetzbarer Arten, Zahl aller Arten) – „übersetzbar“ = Status uebersetzt."""
    return sum(1 for s in UEBERSETZUNG.values() if s[0] == UEBERSETZT), len(Art)


# ---------------------------------------------------------------------------------------------- Bausteine
@dataclass
class Werkstoff:
    """Werkstoff eines Bauteils. `verhalten` linear | elastisch_plastisch | hyperelastisch (WD1/PR4/PR5)."""
    name: str = "Stahl"
    E: float = 210000.0                      # MPa
    nu: float = 0.3
    rho: float = 7.85                        # g/cm³ (= t/m³), wie materials.py
    alpha: float | None = None               # 1/K (Wärmedehnung)
    lam: float | None = None                 # W/(m·K) = mW/(mm·K): Wärmeleitfähigkeit (TM1/TM2)
    c: float | None = None                   # J/(kg·K): spezifische Wärme (erst instationär, TM5)
    t_max: float | None = None               # °C: Werkstoffgrenze (TM6) – Hinweis, wenn die berechnete Temperatur darüber liegt
    Re: float | None = None                  # MPa
    Rm: float | None = None                  # MPa
    verhalten: str = "linear"
    kennlinie: list = field(default_factory=list)         # [[wahre Spannung MPa, plastische Dehnung], …], erste Zeile ε_pl = 0
    verfestigung: str = "isotrop"                         # isotrop | kinematisch
    hyper_modell: str | None = None                       # HYPER_MODELLE
    hyper_parameter: dict = field(default_factory=dict)   # z. B. {"C10": 0.5, "D1": 0.02}
    temperatur_daten: list = field(default_factory=list)  # WD1: [{"T": °C, "E": …, "kennlinie": […]}, …]
    temperatur: float | None = None          # °C: Werkstofftemperatur ohne Temperaturänderung (WD1-Dialog; None = 23 °C)
    zustand: str | None = None               # Datensatz-Zustand (PA: trocken / konditioniert)
    bruchdehnung: float | None = None        # technische Bruchdehnung A (Anteil, nicht %) – Auslastung ε_pl (PR4)
    quelle: str = ""
    # UA6 (U25): starrer Körper – das Bauteil verformt sich nicht (*RIGID BODY über alle Knoten, Bezugsknoten im
    # Schwerpunkt der Knoten); Lager auf seinen Flächen wirken am Bezugsknoten (inp_schreiben._starre_bauteile).
    # E, ν bleiben für die Kontaktsteifigkeit und die Masse (Schwerkraft) stehen.
    starr: bool = False

    @classmethod
    def aus_programm(cls, mat, name=None):
        """Aus dem Werkstoff-Dict des Programms (materials.py: E, nu, rho, Re, Rm, alpha, name …)."""
        m = dict(mat or {})

        def zahl(k):
            v = m.get(k)
            return None if v in (None, "") else float(v)
        w = cls(name=str(name or m.get("name") or "Werkstoff"), E=float(m.get("E", 210000.0)), nu=float(m.get("nu", 0.3)),
                rho=float(m.get("rho", 7.85)), alpha=zahl("alpha"), lam=zahl("lam"), c=zahl("c"), t_max=zahl("t_max"), Re=zahl("Re"),
                Rm=zahl("Rm"), quelle=str(m.get("quelle") or ""))
        for k in ("verhalten", "kennlinie", "verfestigung", "hyper_modell", "hyper_parameter", "temperatur_daten",
                  "zustand"):
            if m.get(k) is not None:                     # WD1-Felder, sobald es sie gibt
                setattr(w, k, m[k])
        w.temperatur = zahl("temperatur")
        w.starr = bool(m.get("starr", False))
        a = zahl("bruchdehnung") if m.get("bruchdehnung") not in (None, "") else zahl("A")
        if a is not None:                                # Angabe in % (Datenblatt) oder als Anteil
            w.bruchdehnung = a / 100.0 if a > 1.0 else a
        return w

    def datensaetze(self):
        """Datensätze des gewählten Zustands je Temperatur, sortiert: [(T °C, E, ν, Kennlinie oder None)]. Fehlt die
        Kennlinie eines Datensatzes, wird sie wie in der Bibliothek aus σ_Y/ε_Y erzeugt (materials, Doku 52 § 2), sonst
        gilt die Kennlinie des Werkstoffs (wie materials.datensatz: fehlende Werte aus dem Werkstoff). Ohne
        Temperaturdaten: leer."""
        daten = list(self.temperatur_daten or [])
        if not daten:
            return []
        zustaende = list(dict.fromkeys(d["zustand"] for d in daten if d.get("zustand")))
        if zustaende:
            z = self.zustand if self.zustand in zustaende else zustaende[0]
            daten = [d for d in daten if d.get("zustand") == z]
        out = {}
        for d in daten:
            T = float(d.get("T", 23.0))
            E = float(d.get("E", self.E))
            nu = float(d.get("nu", self.nu))
            k = d.get("kennlinie")
            if not k and d.get("sigma_y") and d.get("eps_y"):
                from src.materials import kennlinie_aus_streckpunkt
                k = kennlinie_aus_streckpunkt(E, float(d["sigma_y"]), float(d["eps_y"]))
            k = k or self.kennlinie
            out[T] = (T, E, nu, [list(map(float, z)) for z in k] if k else None)
        return [out[T] for T in sorted(out)]

    def basistemperatur(self):
        """Temperatur ohne Temperaturänderung (°C): gewählte Werkstofftemperatur, sonst 23 °C (wie materials.datensatz)."""
        if self.temperatur is not None:
            return float(self.temperatur)
        ts = [d[0] for d in self.datensaetze()]
        return 23.0 if not ts or 23.0 in ts else ts[0]


@dataclass
class Bauteil:
    index: int
    name: str
    werkstoff: Werkstoff = field(default_factory=Werkstoff)
    brep: str = ""                            # B-Rep-Datei im Arbeitsordner (vom Ablauf geschrieben)
    cad_datei: str = ""                       # Herkunft (STEP des Projekts)
    flaechen_zahl: int = 0


@dataclass
class Flaeche:
    """Programmfläche (Nummer wie model_faces: je Bauteil ordered_faces, fortlaufend) ↔ Netzgruppe."""
    nummer: int
    bauteil: int
    hash: str
    schwerpunkt: list = field(default_factory=list)
    inhalt: float = 0.0
    typ: str = ""
    gmsh_tag: int | None = None               # vom Vernetzer eingetragen (PR2)

    @property
    def gruppe(self):
        """Name der Knoten- und Elementflächengruppe im .inp."""
        return f"F{self.nummer}"


@dataclass
class Randbedingung:
    """Randbedingung mit fester Kennung. Werte und Zusatzangaben wie im Programm (bc-Dict)."""
    art: str
    typ: str
    schluessel: str = ""
    anzeige: str = ""
    flaechen: list = field(default_factory=list)          # Programmflächennummern
    hashes: list = field(default_factory=list)
    wert: object = None                                   # Zahl, Vektor (None = frei) oder "" (Lager)
    lastfall: int | None = None                           # bc["load_case"]
    lastfaelle: dict | None = None                        # bc["load_cases"]
    schritte: dict | None = None                          # bc["schritte"] (Faktor je Schritt)
    bauteil: int | None = None                            # Temperatur: Bauteil (None = alle)
    aktiv: bool = True
    optionen: dict = field(default_factory=dict)          # cyl_lock, bedding, remote_point, hinge_axis, load_point …

    def als_bc(self):
        """Form des Programms (für bc_arten und load_case_table: gleiche Regeln wie im Rapid-Modus)."""
        bc = {"type": self.typ, "art": self.art, "value": self.wert, "key": self.schluessel, "display": self.anzeige,
              **self.optionen}
        for k, v in (("load_case", self.lastfall), ("load_cases", self.lastfaelle), ("schritte", self.schritte),
                     ("part_idx", self.bauteil)):
            if v is not None:
                bc[k] = v
        return bc


def verbund_gewaehlt(k):
    """KT2: Verbund nur auf vom Anwender gewählten Flächen – getrennt vernetzt und über *TIE nur dort verbunden
    (wie Rapid, contact.kontakte_mit_flaechen). Ohne Wahl: gemeinsames Netz der Fuge (alle berührenden Flächen)."""
    return k.art == "bonded" and bool(k.kontaktflaechen_a) and bool(k.kontaktflaechen_b)


@dataclass
class Kontaktpaar:
    bauteil_a: int
    bauteil_b: int
    art: str = "bonded"                       # bonded | no_separation | frictionless | frictional
    mu: float = 0.0
    suchabstand: float = 0.0                  # mm (Kontaktsuche des Programms)
    spalt_schliessen: float = 0.0             # mm
    flaechen_a: list = field(default_factory=list)        # Kontaktflächen (Programmflächen), vom Vernetzer bestimmt (PR6)
    flaechen_b: list = field(default_factory=list)
    neben: str | None = None                  # Nebenseite (slave) "a" | "b"; None = automatisch (feineres Netz, PR6)
    # UK2 (U26): vom Anwender gewählte Kontaktflächen (Programmflächen) je Bauteil – gerechnet wird nur auf ihnen (und nur
    # auf ihren Dreiecken, die der Gegenseite zugewandt im Suchabstand liegen). Leer = automatisch (alle Flächen im
    # Suchabstand, PR6). Die Wahl in der Oberfläche baut UA6.
    kontaktflaechen_a: list = field(default_factory=list)
    kontaktflaechen_b: list = field(default_factory=list)
    # TM3 (Doku 60 § 4.3): Wärmeübergang in der Wärmerechnung. waerme: überträgt Wärme (Standard an; Verbund leitet immer
    # ideal über das gemeinsame Netz); h_c: Wärmeübergang in mW/(mm²·K) (= 10⁻³ W/(m²·K)), None = ideal
    waerme: bool = True
    h_c: float | None = None


@dataclass
class Schraube:
    """Schraubenvorspannung (bc["art"] = schraube): Kraft im Anziehschritt, danach festgehalten (Doku 48 § 3.2)."""
    schluessel: str
    bauteil: int | None
    kraft: float                              # N
    anziehschritt: int = 1
    flaechen: list = field(default_factory=list)
    hashes: list = field(default_factory=list)
    lastfall: int | None = None
    lastfaelle: dict | None = None
    aktiv: bool = True
    anzeige: str = ""


@dataclass
class Lastfall:
    nummer: int
    name: str = ""
    # MS2 (Materialstudie, N156): eigener Werkstoff je Bauteil in diesem Lastfall {"<Bauteil-Index>": Werkstoff-Dict des
    # Programms}; None = überall der Werkstoff des Bauteils. Exact rechnet einen solchen Lastfall mit diesen Werkstoffen
    # (eigene CalculiX-Rechnung je Lastfall, kein Werkstoffwechsel zwischen *STEP, `auftrag_fuer_lastfall`).
    werkstoffe: dict | None = None


# Inkremente einer nichtlinearen Rechnung (Anteil der Schrittlast): Start, kleinstes, größtes (PR4, Doku 51 § 7.1).
# Gemessen an P5–P9 (Doku 33 „PR4“ Versuch 5): Start 0,5 / größtes 1 braucht 35 % weniger Rechenzeit als 0,1 / 0,25 bei
# größter Abweichung 1,1 statt 1,05 %. Mit Kraft-Weg je Inkrement (Ausgabe „alle“) feinere Inkremente für genug Punkte.
# Ein Schritt mit den linearen Standardwerten (1, 1) bekommt in einer nichtlinearen Rechnung diese Werte (inp_schreiben).
NL_INKREMENT = (0.5, 1e-5, 1.0)
# PK6: mit Kontakt ein Inkrement je Schritt (Start = größtes = 1,0): ccx bricht bei Divergenz selbst auf (Halbierung, § 7.1);
# gemessen an P14/P16 (Doku 33 „PK6“) 25–35 % weniger Iterationen bei gleicher oder besserer Genauigkeit.
KONTAKT_INKREMENT = (1.0, 1e-5, 1.0)
NL_INKREMENT_VERLAUF = (0.1, 1e-5, 0.25)


@dataclass
class Lastschritt:
    """Ein CalculiX-*STEP. Inkremente als Anteile der Schrittzeit 1."""
    nummer: int
    name: str = ""
    inkrement_start: float = 1.0
    inkrement_min: float = 1e-5
    inkrement_max: float = 1.0
    inkremente_max: int = 100


@dataclass
class Netzvorgaben:
    ordnung: int = 2                          # 2 = Tet10 (C3D10), 1 nur zur Fehlersuche
    h_max: float | None = None                # mm; None = Diagonale/20
    h_min: float | None = None                # mm; None = h_max/20
    kruemmung: int = 12                       # Elemente je Vollkreis
    groessenfeld: dict | None = None          # {"datei": "groesse.npz"} – Hintergrundgitter (PR3)
    fhg_max: int = 500_000                    # Obergrenze Freiheitsgrade (Voranschlag vor dem Vernetzen)
    verfahren_3d: str = "delaunay"            # delaunay (+ Netgen-Optimierung) | hxt (Doku 51 § 1.6/1.7)
    optimierung_hoch: int = 2                 # Mesh.HighOrderOptimize
    threads: int | None = None
    kontakt_h: float | None = None            # mm: Elementgröße an Kontaktflächen (PR6); None = automatisch (h_max/3, mit
                                              # Größenfeld aus dem Voxelergebnis: das Feld, Kontaktbreite/10)


@dataclass
class Ausgabe:
    knotenfelder: list = field(default_factory=lambda: ["U", "S", "E"])   # zusätzlich PEEQ (plastisch), CONTACT (PR6)
    reaktionskraefte: bool = True             # *NODE PRINT RF je Lager (.dat)
    inkremente: str = "schrittende"           # Felder (.frd): schrittende | alle (jedes Inkrement)
    verlauf: bool = True                      # Kraft-Weg je Inkrement: Summen RF und U je Lager-/Lastfläche (.dat, PR4)
    # EX1/E5: Laststufen (Anteil der Endlast), an denen der erste Lastschritt in Teilschritte geteilt wird (Option „ein
    # Schritt“: Stufen der ursprünglichen Lastschritte) – jede Stufe ist dann ein Schrittende, das CalculiX genau trifft
    zwischenstufen: list | None = None
    # XS1 (N96, Anwender): Zwischenschritte (Stellungen) – Felder JEDES konvergierten Inkrements schreiben und lesen, ohne die
    # Schrittweite zu ändern (anders als inkremente = "alle", das feiner rechnet). Kostet nur Schreiben/Lesen; die Ergebnisse
    # der Lastschritte und alle Prüfungen bleiben wie mit „schrittende“. Nur bei nichtlinearer Rechnung wirksam.
    stellungen: bool = True
    # GW2 (Anwender): Zwischenschritte wie in Rapid – jeder Lastschritt in genau so viele gleiche Teilschritte (Startfrage
    # 5 oder 10); jede Teilstufe ist ein Schrittende, das CalculiX genau trifft → Stellungen bei denselben Lastanteilen wie Rapid.
    # None = CalculiX wählt die Schrittweite selbst (XS1). Nur bei nichtlinearer Rechnung wirksam.
    zwischen_teile: int | None = None


@dataclass
class Rechnungssteuerung:
    loeser: str = "AUTO"                      # CX1 (Doku 51 § 1.7): AUTO = PaStiX, wenn das Programm ihn hat, sonst SPOOLES
    threads: int | None = None                # None = alle Kerne
    zeitlimit_s: float | None = None
    ram_reserve_gb: float = 1.0               # Abbruch, wenn weniger frei bleibt
    grosse_verformung: bool = False           # NLGEOM
    ein_schritt: bool = False                 # UK3: alle Lastschritte in einem ccx-Schritt, ccx wählt die Inkremente (Doku 51 § 7.8)
    arbeitsordner_behalten: bool = False      # sonst nach Erfolg gelöscht (bei Fehler immer behalten)


_KLASSEN = {"bauteile": Bauteil, "flaechen": Flaeche, "randbedingungen": Randbedingung, "kontakte": Kontaktpaar,
            "schrauben": Schraube, "lastfaelle": Lastfall, "lastschritte": Lastschritt, "waerme": Randbedingung,
            "waerme_paare": Kontaktpaar}
_EINZEL = {"netz": Netzvorgaben, "ausgabe": Ausgabe, "rechnung": Rechnungssteuerung}


@dataclass
class Auftrag:
    name: str = "Rechnung"
    version: int = FORMAT_VERSION
    einheiten: str = EINHEITEN
    quelle: str = ""                          # Projektdatei
    cad_datei: str = ""
    bauteile: list = field(default_factory=list)
    flaechen: list = field(default_factory=list)
    randbedingungen: list = field(default_factory=list)
    kontakte: list = field(default_factory=list)
    schrauben: list = field(default_factory=list)
    lastfaelle: list = field(default_factory=lambda: [Lastfall(1)])
    lastschritte: list = field(default_factory=lambda: [Lastschritt(1)])
    netz: Netzvorgaben = field(default_factory=Netzvorgaben)
    ausgabe: Ausgabe = field(default_factory=Ausgabe)
    rechnung: Rechnungssteuerung = field(default_factory=Rechnungssteuerung)
    hinweise: list = field(default_factory=list)
    # TM2 (Doku 60): Wärme-Randbedingungen (Typ "thermal") – nur für die Wärmerechnung, die Mechanik sieht sie nie;
    # Bezugstemperatur (spannungsfreier Zustand, °C) des Projekts
    waerme: list = field(default_factory=list)
    bezugstemperatur: float = 23.0
    # TM6: Wärmequellen im Bauteil als Paare [Bauteilindex, Leistung in mW] (gleichmäßig über das Volumen verteilt)
    waerme_quellen: list = field(default_factory=list)
    # WB1 (N71): ganze Bauteile auf fester Temperatur als Paare [Bauteilindex, °C]
    waerme_halten: list = field(default_factory=list)
    # TM3: Flächenpaare „nur Wärme“ (Kontaktpaar, art "thermal") – getrennt von `kontakte`, die Mechanik sieht sie nie
    waerme_paare: list = field(default_factory=list)
    # TW1 (N17): Wärmeabfuhr an Luft als Standard (waerme_luft.py): {"aktiv", "h" W/(m²·K), "t_umgebung" °C oder None,
    # "ausnahmen_flaechen" Programmflächennummern}; None = Standard (aktiv, 7,5 W/(m²·K), Bezugstemperatur)
    waerme_luft: dict | None = None
    # PV1 (Doku 51 § 10.12): Voxel-Vorlauf des Kontakts nach wahrem Abstand – Teilschritte, Ereignisse und Vergleichswerte des
    # Rapid-Modus (vorlauf.aus_ergebnis), dazu „gleitweg“ (vorlauf.gleitweg_tabelle); None = kein Vorlauf
    vorlauf: dict | None = None

    # ------------------------------------------------------------------ JSON
    def als_dict(self):
        return dataclasses.asdict(self)

    @classmethod
    def aus_dict(cls, d):
        d = dict(d)
        v = int(d.get("version", 0))
        if v > FORMAT_VERSION:
            raise AuftragFehler(f"Auftrag im Format {v} – dieses Programm kennt nur bis Format {FORMAT_VERSION}. "
                                "Bitte das Programm aktualisieren.")
        bekannt = {f.name for f in dataclasses.fields(cls)}
        fremd = sorted(set(d) - bekannt)
        if fremd:
            raise AuftragFehler(f"Unbekannte Einträge im Auftrag: {', '.join(fremd)}")
        for k, kl in _KLASSEN.items():
            if k in d:
                d[k] = [_baustein(kl, x) for x in d[k]]
        for k, kl in _EINZEL.items():
            if k in d:
                d[k] = _baustein(kl, d[k])
        if "bauteile" in d:
            for b in d["bauteile"]:
                b.werkstoff = _baustein(Werkstoff, b.werkstoff) if isinstance(b.werkstoff, dict) else b.werkstoff
        return cls(**d)

    def als_json(self):
        return json.dumps(self.als_dict(), ensure_ascii=False, indent=1, allow_nan=False)

    def speichern(self, pfad):
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(self.als_json())
        return pfad

    @classmethod
    def laden(cls, pfad):
        with open(pfad, encoding="utf-8") as f:
            return cls.aus_dict(json.load(f))

    # ------------------------------------------------------------------ Abfragen
    def bauteil(self, i):
        return self.bauteile[int(i)]

    def flaeche(self, nummer):
        for f in self.flaechen:
            if f.nummer == nummer:
                return f
        raise AuftragFehler(f"Fläche {nummer} gibt es im Auftrag nicht.")

    def aktive_randbedingungen(self):
        return [r for r in self.randbedingungen if r.aktiv]

    def uebersetzbarkeit(self):
        """Je aktiver Randbedingung, Schraube und Kontaktpaar (Bezeichnung, Status, Paket, Grund) – für die Meldung vor
        der Rechnung (PR7: was im Exact-Modus nicht übersetzbar ist, vorher klar melden)."""
        out = []
        for r in self.aktive_randbedingungen() + [w for w in self.waerme if w.aktiv]:
            s, p, _, g = uebersetzung(r.art)
            out.append((r.anzeige or r.art, s, p, g))
        for s_ in self.schrauben:
            if s_.aktiv:
                s, p, _, g = uebersetzung(Art.SCHRAUBE)
                out.append((s_.anzeige or "Schraubenvorspannung", s, p, g))
        for k in self.kontakte + self.waerme_paare:
            s, p, _, g = KONTAKT_UEBERSETZUNG.get(k.art, (NICHT_MOEGLICH, "–", "", f"unbekannte Kontaktart „{k.art}“"))
            out.append((f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1} ({k.art})", s, p, g))
        return out

    def pruefen(self):
        """Widersprüche als Liste von Texten (leer = in Ordnung)."""
        fehler = []
        nummern = {f.nummer for f in self.flaechen}
        if len(nummern) != len(self.flaechen):
            fehler.append("Flächennummern doppelt.")
        nb = len(self.bauteile)
        for f in self.flaechen:
            if not 0 <= f.bauteil < nb:
                fehler.append(f"Fläche {f.nummer}: Bauteil {f.bauteil} fehlt.")
        for r in self.waerme:                            # TM2: nur Wärmearten, immer auf Flächen
            if r.typ != "thermal" or Art(r.art) not in WAERMEARTEN:
                fehler.append(f"Wärme-Randbedingung „{r.anzeige or r.art}“: Kennung „{r.art}“/Typ „{r.typ}“ passt nicht.")
        for r in self.randbedingungen + self.waerme:
            try:
                a = Art(r.art)
            except ValueError:
                fehler.append(f"Randbedingung „{r.anzeige}“: unbekannte Kennung „{r.art}“.")
                continue
            if typ_von_art(a) != r.typ:
                fehler.append(f"Randbedingung „{r.anzeige}“: Kennung „{r.art}“ passt nicht zum Typ „{r.typ}“.")
            if a not in (Art.SCHWERKRAFT, Art.TEMPERATUR, Art.VERSCHIEBUNGSFELD):
                if not r.flaechen:
                    fehler.append(f"Randbedingung „{r.anzeige or r.art}“: keine Fläche zugeordnet.")
                fehler += [f"Randbedingung „{r.anzeige or r.art}“: Fläche {n} fehlt." for n in r.flaechen if n not in nummern]
            if r.bauteil is not None and not 0 <= r.bauteil < nb:
                fehler.append(f"Randbedingung „{r.anzeige or r.art}“: Bauteil {r.bauteil} fehlt.")
        teil_von = {f.nummer: f.bauteil for f in self.flaechen}
        for k in self.waerme_paare:                      # TM3: nur Wärme – nie in der Mechanik
            if k.art != NUR_WAERME:
                fehler.append(f"Wärmepaar Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: Art „{k.art}“ passt nicht.")
        for k in self.kontakte + self.waerme_paare:
            if k.h_c is not None and not k.h_c > 0:
                fehler.append(f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: Wärmeübergang h_c muss größer als 0 "
                              "sein (leer = ideal).")
            if not (0 <= k.bauteil_a < nb and 0 <= k.bauteil_b < nb):
                fehler.append(f"Kontakt {k.bauteil_a} ↔ {k.bauteil_b}: Bauteil fehlt.")
            for seite, wahl, teil in (("A", k.kontaktflaechen_a, k.bauteil_a), ("B", k.kontaktflaechen_b, k.bauteil_b)):
                falsch = [n for n in wahl if teil_von.get(n) != teil]
                if falsch:
                    fehler.append(f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: gewählte Kontaktfläche(n) "
                                  f"{', '.join(str(n + 1) for n in falsch)} gehören nicht zu Bauteil {teil + 1} (Seite {seite}).")
        starr = {b.index for b in self.bauteile if b.werkstoff.starr}
        for k in self.kontakte:
            if k.art != "bonded" and k.bauteil_a in starr and k.bauteil_b in starr:
                fehler.append(f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: beide Bauteile sind starr – "
                              "mindestens eines muss sich verformen können (Werkstoff ohne „Starrer Körper“).")
        if starr and len(starr) == len(self.bauteile):
            fehler.append("Alle Bauteile sind starr – es gibt nichts zu rechnen (mindestens ein Bauteil braucht einen "
                          "verformbaren Werkstoff).")
        for b in self.bauteile:
            w = b.werkstoff
            if not (w.E > 0 and -1.0 < w.nu < 0.5 and w.rho > 0):
                fehler.append(f"Bauteil „{b.name}“: Werkstoff ungültig (E {w.E}, ν {w.nu}, ρ {w.rho}).")
            if w.verhalten not in VERHALTEN:
                fehler.append(f"Bauteil „{b.name}“: unbekanntes Werkstoffverhalten „{w.verhalten}“.")
            fehler += [f"Bauteil „{b.name}“, Werkstoff „{w.name}“: {t}" for t in werkstoff_befunde(w)]
        for lf in self.lastfaelle:                       # MS2: Werkstoffe je Lastfall gleich streng prüfen
            for i, m in (lf.werkstoffe or {}).items():
                try:
                    w = Werkstoff.aus_programm(m)
                except Exception as e:                   # noqa: BLE001
                    fehler.append(f"Lastfall {lf.nummer}, Bauteil {int(i) + 1}: Werkstoff unlesbar ({e}).")
                    continue
                if not (w.E > 0 and -1.0 < w.nu < 0.5 and w.rho > 0):
                    fehler.append(f"Lastfall {lf.nummer}, Bauteil {int(i) + 1}: Werkstoff ungültig (E {w.E}, ν {w.nu}, ρ {w.rho}).")
                fehler += [f"Lastfall {lf.nummer}, Werkstoff „{w.name}“: {t}" for t in werkstoff_befunde(w)]
        if [s.nummer for s in self.lastschritte] != list(range(1, len(self.lastschritte) + 1)):
            fehler.append("Lastschritte nicht fortlaufend 1…N nummeriert.")
        if not self.lastfaelle:
            fehler.append("Kein Lastfall.")
        return fehler


def werkstoff_befunde(w):
    """Prüfung des nichtlinearen Teils eines Werkstoffs (Kennlinie, Datensätze je Temperatur): Liste von Texten."""
    from src.materials import kennlinie_pruefen
    out = []
    if w.verfestigung not in ("isotrop", "kinematisch"):
        out.append(f"Verfestigung „{w.verfestigung}“ unbekannt (isotrop oder kinematisch).")
    try:
        saetze = w.datensaetze()
    except (TypeError, ValueError, KeyError) as e:
        return out + [f"Temperaturdaten nicht lesbar ({e})."]
    for T, E, nu, k in saetze:
        if not (E > 0 and -1.0 < nu < 0.5):
            out.append(f"Datensatz {T:g} °C: E {E:g} oder ν {nu:g} ungültig.")
        if w.verhalten == "elastisch_plastisch":
            out += [f"Datensatz {T:g} °C: {t}" for t in kennlinie_pruefen(k, E)]
    if w.verhalten == "elastisch_plastisch" and not saetze:
        out += kennlinie_pruefen(w.kennlinie or None, w.E)
    return out


def _baustein(cls, d):
    if isinstance(d, cls):
        return d
    bekannt = {f.name for f in dataclasses.fields(cls)}
    fremd = sorted(set(d) - bekannt)
    if fremd:
        raise AuftragFehler(f"Unbekannte Einträge in {cls.__name__}: {', '.join(fremd)}")
    return cls(**d)


# ---------------------------------------------------------------------------------------------- aus dem Projekt
_LASTFALL_SCHLUESSEL = ("load_case", "load_cases", "schritt", "schritte")
_NICHT_OPTIONEN = {"type", "art", "subtype", "value", "hashes", "key", "display", "torque_center", "active", "faces",
                   "face_entries", "face_mesh", "part_idx", "face_parts", *_LASTFALL_SCHLUESSEL}


def _hash_teile(h):
    t = str(h).split("_")
    return t[0], [float(v) for v in t[-4:]]


def _toleranzen(diagonale):
    """Wie src/fenster/hilfen.flaechen_toleranzen (dort mit Qt-Importen): Fläche in mm², Koordinaten in mm."""
    s = min(max(float(diagonale or 100.0) / 100.0, 0.1), 100.0)
    return max(1e-2 * s * s, 2e-3), max(1e-2 * s, 2e-3)


def _luft_aus_projekt(daten, flaechen, diagonale, R):
    """TW1: Luft-Angaben des Projekts (waerme.luft) für den Auftrag; Ausnahmen (Bauteil, Hash) → Programmflächennummern."""
    from src.waerme_luft import bereinigt
    luft = bereinigt((daten.get("waerme") or {}).get("luft"))
    nr = []
    if flaechen:
        for p, h in luft["ausnahmen"]:
            try:
                nr.append(int(flaeche_zu_hash(flaechen, h, diagonale, R, p)))
            except AuftragFehler:
                pass
    return {"aktiv": luft["aktiv"], "h": luft["h"], "t_umgebung": luft["t_umgebung"], "ausnahmen_flaechen": sorted(set(nr))}


def _abstaende(flaechen, h, diagonale, R, teil=None):
    """(Flächennummer, Abstand) aller Flächen gleichen Typs zum Hash (Abstand ≤ 1: innerhalb der Toleranz)."""
    typ, w = _hash_teile(h)
    if R is not None:
        import numpy as np
        w = [w[0], *(np.asarray(R, float).T @ np.asarray(w[1:], float)).tolist()]
    tol_a, tol_k = _toleranzen(diagonale)
    for f in flaechen:
        if teil is not None and f.bauteil != teil:
            continue
        t2, v = _hash_teile(f.hash)
        if t2 != typ:
            continue
        yield f, max(abs(v[0] - w[0]) / tol_a, max(abs(a - b) for a, b in zip(v[1:], w[1:])) / tol_k)


def n_deckungsgleich(flaechen, h, diagonale=100.0, R=None):
    """XE1: Zahl der Bauteile mit einer Fläche zu diesem Hash (> 1: deckungsgleiche Flächen, Bauteil nicht eindeutig)."""
    return len({f.bauteil for f, d in _abstaende(flaechen, h, diagonale, R) if d <= 1.0})


def flaeche_zu_hash(flaechen, h, diagonale=100.0, R=None, teil=None, letzte=False):
    """Programmflächennummer zum gespeicherten Flächen-Hash (tolerant wie beim Laden des Projekts); sonst AuftragFehler.
    R: Gitterausrichtung des Projekts (x' = R·x) – die Hashes stehen im gedrehten Rahmen, die Flächen hier im
    Modellsystem; der Schwerpunkt des Hashs wird mit Rᵀ zurückgedreht (Flächeninhalt und Typ bleiben).
    teil: nur Flächen dieses Bauteils (TM3: deckungsgleiche Flächen zweier Bauteile haben denselben Hash – die
    Kontaktflächen je Seite gehören zu ihrem Bauteil).
    letzte (XE1): bei gleichem Abstand die letzte Fläche (wie Rapid beim Laden eines Projekts ohne Bauteil je Fläche)."""
    best, bd = None, math.inf
    for f, d in _abstaende(flaechen, h, diagonale, R, teil):
        if d < bd or (letzte and d == bd):
            best, bd = f.nummer, d
    if bd > 1.0:
        raise AuftragFehler(f"Fläche „{h}“ der Randbedingung gibt es in der Geometrie nicht (Abstand {bd:.2f}).")
    return best


def _vektor(v):
    return [float(str(c).replace(",", ".")) for c in v]


def auftrag_aus_projekt(daten, name="Rechnung", bauteile=None, flaechen=None, quelle="", diagonale=100.0):
    """Auftrag aus einer Projektdatei (dict wie projekt_io._collect_project_data).

    bauteile: Liste der Bauteilnamen (Reihenfolge wie im Programm) oder None (aus „part_names“);
    flaechen: Liste `Flaeche` der Geometrie (geometrie.programm_flaechen) – dann werden die Flächen-Hashes der
    Randbedingungen den Programmflächen zugeordnet; ohne Geometrie bleiben nur die Hashes stehen (Hinweis)."""
    flaechen = list(flaechen or [])
    hinweise = []
    namen = list(bauteile if bauteile is not None else (daten.get("part_names") or []))
    if flaechen:
        n_teile = max(f.bauteil for f in flaechen) + 1
        namen += [f"Bauteil {i + 1}" for i in range(len(namen), n_teile)]
    if not namen:
        namen = ["Bauteil 1"]
    std = daten.get("material") or {}
    pm = {int(k): v for k, v in (daten.get("part_materials") or {}).items()}
    teile = [Bauteil(index=i, name=str(n), werkstoff=Werkstoff.aus_programm(pm.get(i, std)),
                     cad_datei=str(daten.get("cad_path") or ""),
                     flaechen_zahl=sum(1 for f in flaechen if f.bauteil == i)) for i, n in enumerate(namen)]

    # Gitterausrichtung (F21): die Exact-Rechnung braucht keinen Rahmen und rechnet im Modellsystem; nur die
    # Flächen-Hashes stehen im Rahmen (Werte der Randbedingungen stehen im Projekt schon im Modellsystem)
    from src.geometry.grid_frame import ist_einheit, rahmen_aus_projekt
    R = rahmen_aus_projekt(daten.get("grid_frame"))["R"]
    R = None if ist_einheit(R) else R

    from src.bc_arten import flaechen_teile
    mehrdeutig = []

    def nummern(bc, teil=None):
        if not flaechen:
            return []
        hs = list(bc.get("hashes") or [])
        if teil is not None:
            return [flaeche_zu_hash(flaechen, h, diagonale, R, teil) for h in hs]
        out = []
        # XE1 (TM3-Rest): Bauteil je Fläche aus dem Projekt („face_parts“); deckungsgleiche Flächen zweier Bauteile haben
        # denselben Hash – ohne Angabe (ältere Projekte) dieselbe Wahl wie Rapid beim Laden (das letzte Bauteil) und Hinweis
        for h, t in zip(hs, flaechen_teile(bc, hs)):
            if t is not None:
                try:
                    out.append(flaeche_zu_hash(flaechen, h, diagonale, R, t))
                    continue
                except AuftragFehler:
                    pass                                     # Bauteil passt nicht mehr (Geometrie geändert): wie früher
            nr = flaeche_zu_hash(flaechen, h, diagonale, R, None, letzte=True)
            if t is None and n_deckungsgleich(flaechen, h, diagonale, R) > 1:
                mehrdeutig.append(str(bc.get("display") or bc.get("subtype") or bc.get("key") or ""))
            out.append(nr)
        return out

    rbs, schrauben, roh, waerme = [], [], [], []
    for bc in daten.get("bcs") or []:
        typ = bc.get("type")
        try:
            art = Art(bc["art"]) if bc.get("art") is not None else art_aus_text(typ, bc.get("subtype"), bc.get("load_point"),
                                                                                bc.get("load_edge"))
        except (BCArtFehler, ValueError) as e:
            raise AuftragFehler(f"Randbedingung „{bc.get('display') or bc.get('subtype')}“: {e}") from None
        aktiv = bool(bc.get("active", True))
        roh.append(dict(bc, art=art))
        if art == Art.SCHRAUBE:
            schrauben.append(Schraube(schluessel=str(bc.get("key") or ""), bauteil=bc.get("part_idx"),
                                      kraft=float(bc.get("value") or 0.0), anziehschritt=int(bc.get("schritt") or 1),
                                      flaechen=nummern(bc), hashes=list(bc.get("hashes") or []),
                                      lastfall=bc.get("load_case"), lastfaelle=bc.get("load_cases"), aktiv=aktiv,
                                      anzeige=str(bc.get("display") or "")))
            continue
        wert = bc.get("value")
        if isinstance(wert, (list, tuple)):
            wert = [None if c is None else float(c) for c in wert]
        ziel = waerme if typ == "thermal" else rbs           # TM2: Wärme getrennt, die Mechanik sieht sie nie
        ziel.append(Randbedingung(
            art=art.value, typ=typ, schluessel=str(bc.get("key") or ""), anzeige=str(bc.get("display") or bc.get("subtype") or ""),
            flaechen=nummern(bc), hashes=list(bc.get("hashes") or []), wert=wert, lastfall=bc.get("load_case"),
            lastfaelle=bc.get("load_cases"), schritte=bc.get("schritte"),
            bauteil=bc.get("part_idx") if typ == "temperature" else None, aktiv=aktiv,
            optionen={k: v for k, v in bc.items() if k not in _NICHT_OPTIONEN and v is not None}))
    g = daten.get("gravity") or {}
    if g.get("enabled") or g.get("load_cases"):
        vek = _vektor(g.get("vector") or [0, 0, -9.81])
        if any(vek):
            rbs.append(Randbedingung(art=Art.SCHWERKRAFT.value, typ="gravity", schluessel="global_gravity",
                                     anzeige="Schwerkraft", wert=vek, lastfaelle=g.get("load_cases"),
                                     schritte=g.get("schritte"), aktiv=bool(g.get("enabled", True))))
            roh.append({"type": "gravity", "art": Art.SCHWERKRAFT, "value": vek, "schritte": g.get("schritte")})
    if not flaechen and any(r.hashes for r in rbs):
        hinweise.append("Ohne Geometrie: Flächen nur als Hash, keine Programmflächennummern.")
    if mehrdeutig:
        hinweise.append(f"Randbedingung {', '.join(sorted(set(mehrdeutig)))}: Fläche liegt deckungsgleich auf zwei Bauteilen, "
                        "das Projekt sagt nicht, auf welchem (älteres Projekt) – genommen wird das Bauteil wie im Modus Rapid. "
                        "Bitte Randbedingung prüfen und das Projekt neu speichern.")

    from src.ui.load_case_table import case_numbers          # reine Datenlogik (Qt nur, wenn vorhanden)
    lf_namen = {str(k): str(v) for k, v in (daten.get("load_case_names") or {}).items()}
    from src import materialstudie as MS                      # MS2: Werkstoff je Lastfall und Bauteil
    lf_wk = MS.bereinigt(daten.get(MS.SCHLUESSEL), len(teile))
    lastfaelle = [Lastfall(k, lf_namen.get(str(k), ""), werkstoffe=lf_wk.get(str(k)) or None)
                  for k in case_numbers([r for r in roh if r.get("type") != "gravity"])]
    n = schrittzahl([r for r in roh if r.get("active", True)])
    schritte = [Lastschritt(k) for k in range(1, n + 1)]
    kontakte, waerme_paare = [], []
    for c in daten.get("contacts") or []:
        h_c = c.get("h_c")                               # TM3: mW/(mm²·K) im Projekt (wie die Konvektion), leer = ideal
        k = Kontaktpaar(bauteil_a=int(c["part_a"]), bauteil_b=int(c["part_b"]), art=str(c.get("type", "bonded")),
                        mu=float(c.get("mu", 0.0)) if c.get("type") == "frictional" else 0.0,
                        suchabstand=float(c.get("search", 0.0)), spalt_schliessen=float(c.get("close_gap", 0.0)),
                        neben=c.get("neben") if c.get("neben") in ("a", "b") else None,
                        waerme=bool(c.get("waerme", True)), h_c=None if h_c in (None, "") else float(h_c))
        if k.art == NUR_WAERME:                          # TM3: nur Wärme – eigene Liste, die Mechanik sieht das Paar nie
            k.spalt_schliessen, k.waerme = 0.0, True
            if flaechen and (c.get("faces_a") or c.get("faces_b")):
                k.kontaktflaechen_a = sorted(set(nummern({"hashes": c.get("faces_a") or []}, k.bauteil_a)))
                k.kontaktflaechen_b = sorted(set(nummern({"hashes": c.get("faces_b") or []}, k.bauteil_b)))
            waerme_paare.append(k)
            continue
        # UA6 (U26): vom Anwender gewählte Kontaktflächen (Flächen-Hashes „faces_a“/„faces_b“ je Bauteil) – gerechnet wird
        # nur auf ihnen (kontakt.paare), das Kontaktnetz wird an ihnen verfeinert (netzsteuerung.kontakt_groessen);
        # ohne Wahl automatisch. KT2: auch bei Verbund – dann nur diese Flächen verbunden (*TIE, verbund_gewaehlt),
        # ohne Wahl wie bisher gemeinsam vernetzt (alle berührenden Flächen, wie Rapid).
        if flaechen and (c.get("faces_a") or c.get("faces_b")):
            # TM3: je Seite nur Flächen des eigenen Bauteils (deckungsgleiche Flächen haben denselben Hash)
            k.kontaktflaechen_a = sorted(set(nummern({"hashes": c.get("faces_a") or []}, k.bauteil_a)))
            k.kontaktflaechen_b = sorted(set(nummern({"hashes": c.get("faces_b") or []}, k.bauteil_b)))
            if k.kontaktflaechen_a and k.kontaktflaechen_b:
                if k.art != "bonded":                    # Verbund: keine Kontaktflächen der Reibkontakt-Auswertung
                    k.flaechen_a, k.flaechen_b = list(k.kontaktflaechen_a), list(k.kontaktflaechen_b)
            elif k.art == "bonded":                      # Wahl nur auf einer Seite: Verbund wie ohne Wahl (gemeinsames Netz)
                k.kontaktflaechen_a, k.kontaktflaechen_b = [], []
        kontakte.append(k)
    nl_werkstoff = any(b.werkstoff.verhalten != "linear" for b in teile) or any(
        Werkstoff.aus_programm(m).verhalten != "linear" for lf in lastfaelle for m in (lf.werkstoffe or {}).values())
    a = Auftrag(name=name, quelle=str(quelle or ""), cad_datei=str(daten.get("cad_path") or ""), bauteile=teile,
                flaechen=flaechen, randbedingungen=rbs, kontakte=kontakte, schrauben=schrauben, lastfaelle=lastfaelle,
                lastschritte=schritte, hinweise=hinweise, waerme=waerme,
                bezugstemperatur=float((daten.get("waerme") or {}).get("bezugstemperatur", 23.0)),
                waerme_paare=waerme_paare, waerme_luft=_luft_aus_projekt(daten, flaechen, diagonale, R),
                waerme_quellen=[[int(k), float(v)] for k, v in sorted(((daten.get("waerme") or {}).get("quellen") or {}).items(),
                                                                       key=lambda kv: int(kv[0])) if float(v) != 0.0],
                # WB1 (N71): ganze Bauteile auf fester Temperatur (°C)
                waerme_halten=[[int(k), float(v)] for k, v in sorted(((daten.get("waerme") or {}).get("halten") or {}).items(),
                                                                      key=lambda kv: int(kv[0])) if 0 <= int(k) < len(teile)])
    # Optionen der Exact-Rechnung im Projekt ("praezise": {"grosse_verformung": …}; Oberfläche PR7)
    opt = daten.get("praezise") or {}
    a.rechnung.grosse_verformung = bool(opt.get("grosse_verformung", False))
    a.rechnung.ein_schritt = bool(opt.get("ein_schritt", False))
    if nl_werkstoff or kontakte and any(k.art != "bonded" for k in kontakte) or n > 1 or a.rechnung.grosse_verformung:
        kontakt_nl = any(k.art != "bonded" for k in kontakte)
        for s in a.lastschritte:                          # nichtlinear: Inkremente (PR4), mit Kontakt eigene (PK6)
            s.inkrement_start, s.inkrement_min, s.inkrement_max = KONTAKT_INKREMENT if kontakt_nl else NL_INKREMENT
    if nl_werkstoff and "PEEQ" not in a.ausgabe.knotenfelder:
        a.ausgabe.knotenfelder.append("PEEQ")
    if any(k.art != "bonded" for k in kontakte):
        a.ausgabe.knotenfelder.append("CONTACT")
    return a


def auftrag_fuer_lastfall(auftrag, nummer):
    """MS2: Auftrag für die Rechnung von Lastfall `nummer` – mit den Werkstoffen dieses Lastfalls (Lastfall.werkstoffe).
    Ohne eigene Werkstoffe derselbe Auftrag (unverändert). Sonst eine flache Kopie mit kopierten Bauteilen; alles Übrige
    (Ausgabe, Steuerung, Kontakte, Netzvorgaben) bleibt geteilt, damit die Rechnung es wie bisher einstellen kann."""
    if nummer is None:
        return auftrag
    lf = next((x for x in auftrag.lastfaelle if int(x.nummer) == int(nummer)), None)
    je = (lf.werkstoffe if lf is not None else None) or {}
    if not je:
        return auftrag
    a = copy.copy(auftrag)
    a.bauteile = [dataclasses.replace(b, werkstoff=Werkstoff.aus_programm(je[str(b.index)])) if str(b.index) in je else b
                  for b in auftrag.bauteile]
    return a


def hat_lastfall_werkstoffe(auftrag):
    """MS2: Hat irgendein Lastfall eigene Werkstoffe (Materialstudie)?"""
    return any(getattr(x, "werkstoffe", None) for x in auftrag.lastfaelle)


def ist_lager(r):
    return Art(r.art) in LAGERARTEN


# ---------------------------------------------------------------------------------------------------------------------
# UK3: Option „ein Schritt“ (Doku 51 § 7.8) – alle Lastschritte in einem ccx-Schritt, CalculiX wählt die Inkremente selbst
def ein_schritt_stufen(auftrag):
    """Laststufen am Ende der Lastschritte (Anteil der Endlast, aufsteigend, letzte = 1) oder None mit Grund.
    Ein Schritt ersetzt die Schritte nur dann, wenn alle Lasten denselben Verlauf über die Schritte haben (Faktor je Schritt
    = Endwert × gemeinsame Stufe, wachsend): dann hängt der Zustand nur von der Laststufe ab, nicht vom Weg dahin
    (quasistatisch). Schrauben (Anziehschritt), Rückstellung, Haltestufen und Lasten, die nur in einem Teil der Schritte
    wirken, gehen nicht → (None, Grund)."""
    from src.bc_arten import schritt_faktor
    n = len(auftrag.lastschritte)
    if n < 2:
        return None, "es gibt nur einen Lastschritt"
    if any(s.aktiv for s in auftrag.schrauben):
        return None, "eine Schraube wird in einem eigenen Schritt angezogen"
    bezug = None
    for r in auftrag.randbedingungen:
        if not r.aktiv or r.typ == "support":
            continue
        bc = r.als_bc()
        from src.bc_arten import schritt_frei
        if any(schritt_frei(bc, k) for k in range(1, n + 1)):            # OP2 (B3): „frei“ gilt nur je Schritt
            return None, f"„{r.anzeige or r.schluessel}“ ist in einem Lastschritt „frei“"
        f = [schritt_faktor(bc, k, n) for k in range(1, n + 1)]
        if abs(f[-1]) < 1e-12:
            if any(abs(x) > 1e-12 for x in f):
                return None, f"„{r.anzeige or r.schluessel}“ wirkt nur in einem Teil der Schritte"
            continue
        stufe = [x / f[-1] for x in f]
        if bezug is None:
            bezug = stufe
        elif any(abs(a - b) > 1e-9 for a, b in zip(stufe, bezug)):
            return None, "die Lasten haben unterschiedliche Verläufe über die Schritte"
    if bezug is None:
        return None, "keine Last mit Schrittfaktor"
    if bezug[0] <= 1e-9 or any(b <= a + 1e-9 for a, b in zip(bezug, bezug[1:])):
        return None, "die Last wächst nicht in jedem Schritt (Haltestufe, Rückstellung oder Schritt ohne Last)"
    return bezug, ""


def ein_schritt_setzen(auftrag):
    """Auftrag auf einen Schritt umstellen (an Ort und Stelle): ein Lastschritt, keine Faktoren je Schritt (die Last rampt von
    0 auf den Endwert), Ausgabe je Inkrement (aus ihnen werden die Ergebnisse der Laststufen gewählt). Rückgabe: Zustand
    für `ein_schritt_zurueck`."""
    alt = dict(lastschritte=auftrag.lastschritte, schritte=[(r, r.schritte) for r in auftrag.randbedingungen],
               inkremente=auftrag.ausgabe.inkremente, inkremente_max=auftrag.lastschritte[0].inkremente_max)
    n = len(auftrag.lastschritte)
    auftrag.lastschritte = [dataclasses.replace(auftrag.lastschritte[0], nummer=1, inkremente_max=100 * n)]
    for r in auftrag.randbedingungen:
        r.schritte = None
    auftrag.ausgabe.inkremente = "alle"
    return alt


def ein_schritt_zurueck(auftrag, alt):
    auftrag.lastschritte = alt["lastschritte"]
    for r, s in alt["schritte"]:
        r.schritte = s
    auftrag.ausgabe.inkremente = alt["inkremente"]
