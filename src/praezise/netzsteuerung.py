"""Netzsteuerung der Exact-Rechnung (PR3, Doku 51 § 6): Größenfeld h(x) aus Voxelergebnis und Geometrie.

Credo: fein nur, wo es nötig ist. Das Größenfeld liegt auf einem kartesischen Hintergrundgitter im Modellsystem
(`Groessenfeld`); der Vernetzer (eigener Prozess) gibt es Gmsh als Feld „Structured“ (trilinear, binäre Datei).
Ohne Qt, ohne Gmsh, ohne GPU-Solver (numpy/scipy, Geometrie über OCP/build123d, Maske über PyVista).

Größe je Gitterknoten = Minimum der Anforderungen (Code in `URSACHEN`), danach Untergrenze h_min, Übergang (Faktor
`wachstum` je Elementlänge) und die Obergrenze der Freiheitsgrade (Voranschlag vor dem Vernetzen):

Aus dem Voxelergebnis (`VoxelDaten`, je Voxelknoten):
  1 Spannungshöhe (Plan V5 § 1.3):  h = h_s + (h_max − h_s)·clamp(1 − σ_v/(α·σ_b), 0, 1)^p,
    σ_b = min(Re, σ_max*) je Bauteil (ohne Re nur σ_max*), σ_max* = größte Von-Mises-Spannung ohne die Umgebung der
    Singularitäten; h_s = `faktor_spannung`·h_max (die Spannungshöhe allein ist kein Fehlermaß: eine gleichmäßig hoch
    belastete Zone braucht kein feines Tet10-Netz).
  2 Krümmung des Spannungsfelds: Tet10 hat im Element lineare Spannungen, der Fehler wächst mit der zweiten
    Ableitung: e ≈ h²·|∂²σ|/8 (lineare Interpolation über die Elementlänge h). Aus den Voxelknoten als Sprung des Sprungs zwischen Nachbarzellen (zweite Differenz
    entlang der 3 Achsen und 6 Flächendiagonalen, je Spannungskomponente) mit dem
    Bezug σ_b = örtliche Von-Mises-Spannung, mindestens bezug_anteil·σ_max* → h = √(8·fehlerziel·σ_b/|∂²σ|).
  3 Sprung zwischen Zellen (erste Differenz, Fehlerschätzer des Voxelmodells) → h = sprung·σ_max*/|∇σ|; nur zur
    Entwicklung (Standard aus, Doku 33 „PR3“).
  4 Verformung: Verschiebungsgradient |∇u| > `dehnung_gross` (Drehung/Dehnung, für große Verformungen) → h_max/2.
  5 Kontaktzonen: geschlossene Kontaktpunkte → h = Kontaktbreite/`kontakt_elemente` (ohne Breite: Voxelkante).
  An Singularitäten (scharfe Innenkante, Rand eines starren Lagers, Punkt-/Kantenlast) wird aus 1–3 nicht feiner als
  `singular_faktor`·Voxelkante (8): der Rechenwert dort wächst mit jeder Verfeinerung.
Aus der Geometrie (auch ohne Voxelergebnis):
  6 dünne Wände: örtliche Wanddicke t (größte einbeschriebene Kugel, Abstandstransformation der Maske) → h = t/n.
  7 konkave Radien (Kerben, Bohrungen): h = 2πr/`elemente_kreis` im Abstand ≤ r von der Fläche.
  Ohne Voxelergebnis zusätzlich scharfe Innenkanten: h = `faktor_innenkante`·h_max in ihrer Nähe.
Danach: 9 Übergang (h(x) ≤ h(y) + (wachstum − 1)·|x − y|₁, exakt über kumulierte Minima je Achse),
10 Obergrenze der Freiheitsgrade (alle Größen gleichmäßig vergrößert, bis der Voranschlag passt).

Eine Nachverfeinerung aus dem Exact-Ergebnis (Fehlerschätzer je Tet10) wurde gemessen und verworfen: langsamer und
ungenauer als das Startfeld (Doku 33 „PR3b“). Regler „nur Spitzen genau ↔ überall genau“: `STUFEN`, `stufe_steuerung`.
"""
import json
import math
import struct
import time
from dataclasses import asdict, dataclass, field, replace

import numpy as np

URSACHEN = {0: "Grundgröße h_max", 1: "Spannungshöhe", 2: "Krümmung des Spannungsfelds", 3: "Sprung zwischen Zellen",
            4: "Verformung", 5: "Kontakt", 6: "dünne Wand", 7: "konkaver Radius", 8: "Singularität (begrenzt)",
            9: "Übergang", 10: "Obergrenze FHG", 11: "scharfe Innenkante", 12: "Vorgabe von Hand", 13: "Kontaktrundung"}
# EX1/E4: Nebenseite gilt als „in der Kontaktzone aus Rapid“, wenn mindestens die Hälfte ihrer Punkte dort liegt
KONTAKTZONE_ANTEIL = 0.5
# Voranschlag der Freiheitsgrade: FHG ≈ FHG_JE_VOLUMEN·∫ dV/h³ + FHG_JE_FLAECHE·∫ dA/h² (Tet10, Gmsh Delaunay + Netgen;
# geeicht an 20 Läufen von PR3/PR3b (kleinster größter Fehler): gemessen/Voranschlag 0,79…1,26 – H3 darunter, Messhalterung
# darüber, Doku 33 „PR3b“; der Vernetzer skaliert das Feld einmal nach, wenn das Netz die Obergrenze überschreitet)
FHG_JE_VOLUMEN = 15.01
FHG_JE_FLAECHE = 20.86


@dataclass
class Steuerung:
    """Einstellungen des Größenfelds (Längen in mm). None = aus der Geometrie (Doku 51 § 6.2)."""
    h_max: float | None = None              # None: Diagonale/20 (wie der Vernetzer ohne Feld)
    h_min: float | None = None              # None: h_max/200
    alpha: float = 0.8                      # Formel 1.3
    p: float = 2.0                          # Formel 1.3
    faktor_spannung: float = 0.5            # untere Grenze des Spannungsterms = faktor·h_max (1.0 = aus)
    fehlerziel: float = 0.01                # zulässiger Fehler je Element relativ zum Bezug (Krümmung, Nachverfeinerung)
    bezug_anteil: float = 0.3               # Bezug = örtliche Spannung, mindestens bezug_anteil·σ_max*
    sprung: float | None = None             # Sprungkriterium (Entwicklung; None = aus)
    glaettung: int = 1                      # Mittelungsdurchgänge der Voxelspannungen vor den Differenzen
    zellen_max: int = 4_000_000             # Voxelauswertung: Hüllquader höchstens so viele Zellen (sonst k³ Voxel je Zelle)
    dehnung_gross: float = 0.1              # |∇u| darüber: Verformungsterm (NZ1: war 0,01 – dann halbe Grundgröße auf 80 % der Fläche des
                                            # Schnapphakens, Mittel 38 593 → 24 710, Fein 183 582 → 86 808 FHG im Voranschlag)
    kontakt_elemente: float = 3.0           # Elemente über die Kontaktbreite (NZ1: war 10; die Breite aus dem Voxelnetz ist
                                            # auf ~3 Voxelkanten genau, 10 Elemente darüber lösten Rauschen auf)
    singular_faktor: float = 0.5            # h an Singularitäten ≥ faktor·Voxelkante
    singular_abstand: float = 3.0           # Umgebung der Singularitäten in Voxelkanten (wie result_warnings)
    elemente_dicke: float = 2.0             # Elemente über die Wanddicke bei Biegung (ohne Voxelergebnis immer)
    elemente_dicke_membran: float = 1.0     # … wenn die Spannung über die Dicke fast gleich ist (Voxelergebnis)
    biegung_schwelle: float = 0.1           # Biegung, wenn |∇σ|·Wanddicke ≥ schwelle·σ_max*
    elemente_kreis: float = 24.0            # Elemente je Vollkreis an konkaven Radien
    elemente_kreis_form: float = 6.0        # Rundungen ohne Belastung (Voxelergebnis): nur die Form abbilden
    faktor_innenkante: float = 0.25         # ohne Voxelergebnis: h an scharfen Innenkanten = faktor·h_max
    kruemmung: float | None = None          # Elemente je Vollkreis an Rundungen (Form); None = Netzvorgaben.kruemmung
    kontakt_teiler: float = 3.0             # Kontaktflächen ohne Vorgabe (UA2): Nebenseite h = örtliche Größe/teiler (0 = aus)
    kontakt_haupt_faktor: float = 2.0       # … Hauptseite gröber: faktor·h der Nebenseite (CalculiX: Nebenseite feiner)
    kontakt_h: float | None = None          # Kontaktflächen von Hand (mm, Nebenseite); None = kontakt_teiler
    # EX6 (N198): kleine AUSSENrundungen an Kontaktflächen (Kantenrundung, über die die Gegenseite gleitet) fein: h = r/teiler
    # (0 = aus); die ihr zugewandten Flächen der Gegenseite gegen_faktor·h im Gleitstreifen. Grob facettiert lenkt die Rundung
    # die Kontaktkraft in Richtung der Facettennormale (Schnapphaken: Tangential/Normal 0,57–0,73 statt 0,18, Spannung neben
    # statt an der Kontaktstelle, Doku 33 „EX6“). Unabhängig von der Kontaktgröße der übrigen Fläche (kontakt_groessen vorher).
    kontakt_rundung_teiler: float = 4.0
    kontakt_rundung_gegen_faktor: float = 2.0
    flaechen: list = field(default_factory=list)   # Verfeinerung an gewählten Flächen (UA2): [{"hashes": [...],
                                            # "h": mm, "wachstum": Faktor je Elementlänge (≤ wachstum wirkt)}]
    wachstum: float = 1.5                   # Übergang: Faktor je Elementlänge entlang der Achsen (diagonal ≤ 1,87)
    fhg_max: int = 500_000                  # Obergrenze Freiheitsgrade (Voranschlag)
    gitter_max: int = 2_000_000             # Knoten des Hintergrundgitters höchstens (Gitter so fein wie möglich)
    kontakt_fehlerfaktor: float = 4.0       # NZ1: mit Kontakt (Rapid-Ergebnis): Fehlerziel × Faktor (gröber). Kontaktrechnungen laufen
                                            # einkernig und ihre Zeit hängt an den Inkrementen; P18: 52 791 FHG/1806 s (Suite-Netz) gegen
                                            # 25 998 FHG/338 s bei gleicher Güte der Messgrößen (Doku 33 „NZ1“)
    kontakt_teiler_rapid: float = 2.0       # NZ1: mit Kontakt und Rapid-Ergebnis: Kontaktteiler höchstens so groß (Fein 5 → 464 046 FHG, 2 → 194 040;
                                            # das Netz ohne Rapid-Ergebnis bleibt unverändert)
    kontakt_elemente_faktor: float = 0.5    # NZ1: mit Kontakt (Rapid-Ergebnis): Elemente über die Kontaktbreite × Faktor
    speicher_pruefen: bool = False           # NZ1: Obergrenze an den freien Arbeitsspeicher anpassen (nur im Programm, nicht in der Suite:
                                            # dort müssen die Netze reproduzierbar sein)
    speicher_hinweis: str = ""               # NZ1: Meldung, wenn die Obergrenze wegen knappen Arbeitsspeichers gesenkt wurde (nur Ausgabe)


@dataclass
class VoxelDaten:
    """Voxelergebnis für die Netzsteuerung (je Voxelknoten). `rahmen`: Knoten im Gitterrahmen (Lage auf dem
    Voxelgitter), `punkte`: dieselben Knoten im Modellsystem (Gitterausrichtung F21: punkte = rahmen·R)."""
    punkte: np.ndarray                      # (n, 3) Modellsystem
    rahmen: np.ndarray                      # (n, 3) Gitterrahmen
    spannung: np.ndarray                    # (n, 6) xx, yy, zz, xy, yz, xz (MPa)
    vm: np.ndarray                          # (n,) Von-Mises (MPa)
    verschiebung: np.ndarray | None = None  # (n, 3)
    teil: np.ndarray | None = None          # (n,) Bauteil
    kontakt_punkte: np.ndarray | None = None  # (k, 3) geschlossene Kontaktpunkte (Modellsystem)
    kontakt_h: np.ndarray | None = None     # (k,) gewünschte Größe je Kontaktpunkt
    pitch: np.ndarray | None = None         # (3,) Voxelkante je Achse; None = aus den Knoten
    # EX1/E4: größte Von-Mises-Spannung im Verlauf (Stellungen des großen Gleitens) als Bezug der relativen Kriterien, wenn
    # der Endzustand fast entlastet ist (eingerasteter Schnapphaken: sonst verfeinert das Feld Rauschen); 99,5-%-Wert je
    # Stellung (ungeglättet, Spitzen an Kanten zählen nicht); None = Endzustand
    sigma_bezug: float | None = None


@dataclass
class Groessenfeld:
    """Größenfeld auf einem kartesischen Gitter (Modellsystem): h[i, j, k] am Punkt ursprung + schritt·(i, j, k)."""
    ursprung: np.ndarray
    schritt: float
    h: np.ndarray                           # (nx, ny, nz) float32 mm
    ursache: np.ndarray                     # (nx, ny, nz) int8, Schlüssel von URSACHEN
    maske: np.ndarray | None = None         # (nx, ny, nz) bool: Knoten im Material
    singular: np.ndarray | None = None      # (k, 3) Punkte an Singularitäten (für die Nachverfeinerung)
    info: dict = field(default_factory=dict)

    @property
    def n(self):
        return np.array(self.h.shape)

    @property
    def h_max(self):
        return float(self.h.max())

    @property
    def h_min(self):
        return float(self.h.min())

    def knoten(self):
        """Koordinaten aller Gitterknoten (nx·ny·nz, 3), C-Reihenfolge wie h.ravel()."""
        ax = [self.ursprung[a] + self.schritt * np.arange(self.n[a]) for a in range(3)]
        return np.stack(np.meshgrid(*ax, indexing="ij"), axis=-1).reshape(-1, 3)

    def werte_an(self, punkte):
        """h an beliebigen Punkten (trilinear wie Gmsh; außerhalb des Gitters der Randwert)."""
        from scipy.ndimage import map_coordinates
        q = (np.atleast_2d(np.asarray(punkte, float)) - self.ursprung) / self.schritt
        return map_coordinates(self.h.astype(np.float64), q.T, order=1, mode="nearest")

    def fhg_schaetzung(self):
        """Voranschlag der Freiheitsgrade: FHG_JE_VOLUMEN·∫ dV/h³ + FHG_JE_FLAECHE·∫ dA/h² über das Material."""
        return _fhg(self.h, self.maske, self.schritt)

    def anteile(self):
        """Anteil der Materialknoten je Ursache (für Meldung und Doku)."""
        m = self.maske if self.maske is not None else np.ones(self.h.shape, bool)
        u = self.ursache[m]
        return {URSACHEN[int(k)]: float((u == k).mean()) for k in np.unique(u)}

    def pyvista(self):
        """Feld zur Anzeige (PR7): pv.ImageData mit „Netzgröße h (mm)“, „Ursache“ und „Material“."""
        import pyvista as pv
        g = pv.ImageData(dimensions=tuple(int(v) for v in self.n), spacing=(self.schritt,) * 3,
                         origin=tuple(float(v) for v in self.ursprung))
        g.point_data["Netzgröße h (mm)"] = self.h.ravel(order="F")
        g.point_data["Ursache"] = self.ursache.ravel(order="F").astype(np.int32)
        if self.maske is not None:
            g.point_data["Material"] = self.maske.ravel(order="F").astype(np.uint8)
        return g

    def speichern(self, pfad):
        np.savez_compressed(pfad, ursprung=self.ursprung, schritt=self.schritt, h=self.h, ursache=self.ursache,
                            maske=self.maske if self.maske is not None else np.zeros(0, bool),
                            singular=self.singular if self.singular is not None else np.zeros((0, 3)),
                            info=np.array(json.dumps(self.info, ensure_ascii=False)))
        return pfad

    @classmethod
    def laden(cls, pfad):
        with np.load(pfad) as d:
            m, s = d["maske"], d["singular"]
            return cls(ursprung=np.asarray(d["ursprung"], float), schritt=float(d["schritt"]), h=d["h"],
                       ursache=d["ursache"], maske=m if m.size else None, singular=s if len(s) else None,
                       info=json.loads(str(d["info"])))

    def schreibe_gmsh(self, pfad):
        """Binärdatei für das Gmsh-Feld „Structured“: Ursprung (3 double), Schritt (3 double), Knotenzahl (3 int),
        Werte (double, Index i·ny·nz + j·nz + k). Geprüft an einem Würfel (Doku 33 „PR3“)."""
        with open(pfad, "wb") as f:
            f.write(struct.pack("3d", *[float(v) for v in self.ursprung]))
            f.write(struct.pack("3d", self.schritt, self.schritt, self.schritt))
            f.write(struct.pack("3i", *[int(v) for v in self.n]))
            f.write(np.ascontiguousarray(self.h, dtype=np.float64).tobytes())
        return pfad


# ---------------------------------------------------------------------------------------------------------------------
def _randknoten(maske):
    from scipy import ndimage
    return maske & ~ndimage.binary_erosion(maske)


def _fhg(h, maske, g, rand=None):
    m = maske if maske is not None else np.ones(h.shape, bool)
    r = _randknoten(m) if rand is None else rand
    return float(FHG_JE_VOLUMEN * np.sum(g ** 3 / h[m].astype(np.float64) ** 3)
                 + FHG_JE_FLAECHE * np.sum(g ** 2 / h[r].astype(np.float64) ** 2))


def skalierung_fhg(h, maske, g, h_max, fhg_max, zusatz=None, wahl=None, c_max=None):
    """Faktor s ≥ 1, mit dem die Größen (höchstens h_max) wachsen müssen, damit der Voranschlag fhg_max einhält
    (Bisektion auf dem schon geglätteten Feld; das Glätten danach ändert die Zahl nur wenig). EX3: `zusatz(c)` = weitere
    FHG beim Faktor c (Kontaktzonen, kontakt_fhg), `wahl` = nur diese Knoten wachsen (gestuftes Vergröbern), `c_max` =
    höchstens dieser Faktor (reicht er nicht, Rückgabe c_max)."""
    m = maske if maske is not None else np.ones(h.shape, bool)
    r = _randknoten(m)
    wm = wahl[m] if wahl is not None else np.ones(int(m.sum()), bool)
    wr = wahl[r] if wahl is not None else np.ones(int(r.sum()), bool)
    hm, hr = h[m].astype(np.float64), h[r].astype(np.float64)
    fest = (FHG_JE_VOLUMEN * np.sum(g ** 3 / hm[~wm] ** 3) + FHG_JE_FLAECHE * np.sum(g ** 2 / hr[~wr] ** 2))
    hm, hr = hm[wm], hr[wr]

    def zahl(c):
        return (fest + FHG_JE_VOLUMEN * np.sum(g ** 3 / np.minimum(hm * c, h_max) ** 3)
                + FHG_JE_FLAECHE * np.sum(g ** 2 / np.minimum(hr * c, h_max) ** 2) + (zusatz(c) if zusatz else 0.0))
    a, b = 1.0, 2.0
    while zahl(b) > fhg_max and b < 1e4:
        if c_max is not None and b >= c_max:
            return float(c_max)
        a, b = b, 2 * b
    if c_max is not None:
        b = min(b, float(c_max))
        if zahl(b) > fhg_max:
            return float(c_max)
    for _ in range(40):
        c = 0.5 * (a + b)
        a, b = (c, b) if zahl(c) > fhg_max else (a, c)
    return b


# EX3 (Befund KR4b, EF1): Die Kontaktzonen setzt der Vernetzer als eigene Abstandsfelder (vernetzer._feld_setzen), sie
# standen nicht im Voranschlag – Spindel_kurz mit Referenz: Voranschlag 322 169, erstes Netz 717 831 FHG. Zusatz je Paar
# (Tet10 wie _fhg): Nebenseite Schicht 2·h bei h, danach Zuwachs z je mm (∫dx/(h + z·x)³ = 1/(2·z·h²)); Hauptseite Schicht
# max(2·h_haupt, Suchabstand) bei h_haupt. Fläche = Kontaktflächen der Nebenseite (beide Zonen liegen an ihr).
KONTAKT_ZUWACHS_FHG = 0.3                 # wie vernetzer.KONTAKT_ZUWACHS
# Gestuftes Vergröbern bei Überschreitung der Obergrenze (EX3): zuerst Knoten mit kleiner Spannung (Grundgröße, dünne
# Wand, Übergang), dann das übrige Feld außerhalb der Kontaktzone, je höchstens um VERGROEBERN_STUFE_MAX; erst danach
# alles einschließlich der Kontaktflächen
VERGROEBERN_ERST = (0, 6, 9)
VERGROEBERN_STUFE_MAX = 2.0


def kontakt_fhg(kk, h_max, c=1.0):
    """EX3: Freiheitsgrade der Kontaktzonen (zusätzlich zum Feld) beim Faktor c auf die Kontaktgrößen."""
    z = KONTAKT_ZUWACHS_FHG
    s = 0.0
    for p in ((kk or {}).get("paare") or {}).values():
        A = float(p.get("flaeche_neben") or 0.0)
        if A <= 0:
            continue
        hn = min(float(p["h_neben"]) * c, h_max)
        hh = min(float(p["h_haupt"]) * c, h_max)
        if hn < h_max:
            s += A * (FHG_JE_VOLUMEN * (2.0 + 1.0 / (2.0 * z)) + FHG_JE_FLAECHE) / hn ** 2
        if hh < h_max:
            tiefe = max(2.0 * hh, float(p.get("such") or 0.0))
            s += A * (FHG_JE_VOLUMEN * (tiefe / hh + 1.0 / (2.0 * z)) + FHG_JE_FLAECHE) / hh ** 2
    return s


def uebergang(h, g, wachstum):
    """Übergang begrenzen: h(x) ≤ h(y) + γ·|x − y|₁ mit γ = wachstum − 1 (Kegel in der 1-Norm, getrennt je Achse exakt
    über kumulierte Minima, je Achse vorwärts und rückwärts). Entlang der Achsen wächst h je Elementlänge höchstens um
    den Faktor `wachstum`, diagonal um 1 + √3·γ."""
    h = np.asarray(h, np.float64).copy()
    s = (float(wachstum) - 1.0) * g
    for a in range(3):
        n = h.shape[a]
        form = [1, 1, 1]
        form[a] = n
        i = np.arange(n, dtype=np.float64).reshape(form) * s
        h = np.minimum(h, np.minimum.accumulate(h - i, axis=a) + i)
        r = np.flip(h, axis=a)
        r = np.minimum(r, np.minimum.accumulate(r - i, axis=a) + i)
        h = np.flip(r, axis=a)
    return h


def _gitter_zu(knoten_idx, g_form):
    return np.ravel_multi_index(tuple(knoten_idx.T), g_form)


def _streuen_min(feld, ursache, P, werte, code, ursprung, g):
    """Werte an Punkten P auf die 8 Ecken der Gitterzelle verteilen (Minimum) – erhält feine Stellen sicher.
    code: Ursache (Zahl oder je Punkt); ein Knoten bekommt die Ursache des Punkts mit dem kleinsten Wert."""
    n = np.array(feld.shape)
    q = np.floor((P - ursprung) / g).astype(np.int64)
    ok = np.all((q >= 0) & (q < n - 1), axis=1)
    q, w = q[ok], np.asarray(werte, np.float64)[ok]
    c = np.broadcast_to(np.asarray(code, np.int8), (len(ok),))[ok]
    flach = feld.reshape(-1)
    u = ursache.reshape(-1)
    for d in np.ndindex(2, 2, 2):
        np.minimum.at(flach, _gitter_zu(q + np.array(d), feld.shape), w)
    for d in np.ndindex(2, 2, 2):
        lin = _gitter_zu(q + np.array(d), feld.shape)
        gleich = flach[lin] == w
        u[lin[gleich]] = c[gleich]


def _naehe(feld, ursache, punkte, radius, wert, code, ursprung, g):
    """Alle Gitterknoten im Abstand ≤ radius (je Punkt oder Zahl) von `punkte`: h ≤ wert (je Punkt oder Zahl)."""
    from scipy.spatial import cKDTree
    P = np.atleast_2d(np.asarray(punkte, float))
    if not len(P):
        return
    r = np.broadcast_to(np.asarray(radius, float), (len(P),))
    w = np.broadcast_to(np.asarray(wert, float), (len(P),))
    n = np.array(feld.shape)
    lo = np.clip(np.floor((P.min(axis=0) - r.max() - ursprung) / g).astype(int), 0, n - 1)
    hi = np.clip(np.ceil((P.max(axis=0) + r.max() - ursprung) / g).astype(int), 0, n - 1)
    ax = [np.arange(lo[a], hi[a] + 1) for a in range(3)]
    idx = np.stack(np.meshgrid(*ax, indexing="ij"), axis=-1).reshape(-1, 3)
    X = ursprung + g * idx
    baum = cKDTree(P)
    # je Gitterknoten: kleinster Wert unter den Punkten, deren Radius ihn erreicht (Radien ähnlich → k nächste genügen)
    k = int(min(8, len(P)))
    dist, j = baum.query(X, k=k, distance_upper_bound=float(r.max()))
    dist, j = dist.reshape(len(X), k), j.reshape(len(X), k)
    gueltig = np.isfinite(dist)
    jj = np.where(gueltig, j, 0)
    gueltig &= dist <= r[jj]
    wk = np.where(gueltig, w[jj], np.inf).min(axis=1)
    sel = np.isfinite(wk)
    lin = _gitter_zu(idx[sel], feld.shape)
    flach, u = feld.reshape(-1), ursache.reshape(-1)
    neu = wk[sel] < flach[lin]
    flach[lin[neu]] = wk[sel][neu]
    u[lin[neu]] = code


# ---------------------------------------------------------------------------------------------- Geometrie
def _shape(s):
    return getattr(s, "wrapped", s)


def huellquader(shapes):
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for s in shapes:
        b = s.bounding_box()
        lo = np.minimum(lo, [b.min.X, b.min.Y, b.min.Z])
        hi = np.maximum(hi, [b.max.X, b.max.Y, b.max.Z])
    return lo, hi


def oberflaeche(shape, toleranz):
    """Dreiecksnetz der Oberfläche eines Bauteils (pv.PolyData)."""
    import pyvista as pv
    from build123d import Shape
    s = shape if hasattr(shape, "tessellate") else Shape(shape)
    v, t = s.tessellate(float(toleranz), 0.2)
    V = np.array([[p.X, p.Y, p.Z] for p in v], float)
    T = np.asarray(t, np.int64)
    return pv.PolyData(V, np.hstack([np.full((len(T), 1), 3), T]).ravel())


def materialmaske(shapes, ursprung, g, n):
    """Gitterknoten im Material (alle Bauteile), über die Oberflächennetze (PyVista, CPU)."""
    import pyvista as pv
    ref = pv.ImageData(dimensions=tuple(int(v) for v in n), spacing=(g, g, g), origin=tuple(float(v) for v in ursprung))
    m = np.zeros(tuple(int(v) for v in n), bool)
    for s in shapes:
        img = oberflaeche(s, 0.25 * g).voxelize_binary_mask(reference_volume=ref)
        m |= np.asarray(img.point_data["mask"]).reshape(tuple(int(v) for v in n), order="F") > 0
    return m


def lokale_dicke(maske, g, r_max):
    """Örtliche Wanddicke je Materialknoten: Durchmesser der größten einbeschriebenen Kugel, die den Knoten (auf das
    1,5-fache vergrößert) enthält (Abstandstransformation der Maske, Radien geometrisch gestuft bis r_max). Knoten in
    dickeren Bereichen: inf."""
    from scipy import ndimage
    d = ndimage.distance_transform_edt(maske) * g - 0.5 * g          # ≈ Abstand zur Oberfläche
    T = np.where(maske, 2.0 * np.maximum(d, 0.25 * g), np.inf)
    r = 0.5 * g
    while r <= r_max:
        zentren = d >= r
        if not zentren.any():
            break
        # 1,5·r + g: Knoten an Ecken der Wand (Kugel erreicht die Kante nicht, Abstand bis √2·r) und am Rand. Große
        # Kugeln auf einem gröberen Gitter (f Knoten je Zelle, f·g ≤ r/2; Abstand zur Zelle eines Mittelpunkts)
        f = max(1, int(r / (2.0 * g)))
        if f == 1:
            bedeckt = (ndimage.distance_transform_edt(~zentren) * g <= 1.5 * r + g) & maske
        else:
            n0 = zentren.shape
            Z = np.pad(zentren, [(0, (-s) % f) for s in n0])
            Z = Z.reshape(Z.shape[0] // f, f, Z.shape[1] // f, f, Z.shape[2] // f, f).any(axis=(1, 3, 5))
            a = ndimage.distance_transform_edt(~Z) * (f * g)
            a = np.repeat(np.repeat(np.repeat(a, f, 0), f, 1), f, 2)[:n0[0], :n0[1], :n0[2]]
            bedeckt = (a <= 1.5 * r + g) & maske
        T[bedeckt] = 2.0 * r * 1.118                                   # Mitte der Stufe [r, 1,25·r)
        r *= 1.25
    if (d >= r).any():                                                 # dicker als 2·r_max: keine Anforderung
        bedeckt = (ndimage.distance_transform_edt(~(d >= r)) * g <= 1.5 * r + g) & maske
        T[bedeckt] = np.inf
    return T


def konkave_radien(shape, n_kreis, schritt_max, alle=False):
    """Konkave Zylinder- und Torusflächen (Bohrungen, Kehlen, Kerben) eines Bauteils: [(Punkte (k, 3), Radius)].
    Konkav: Außennormale zeigt zur Krümmungsmitte (wie singularities.concave_features); Abtastung etwa alle
    min(Radius, schritt_max) – lange Kehlen bleiben lückenlos. alle=True: auch konvexe Flächen, je Eintrag
    (Punkte, Radius, konkav)."""
    from src.geometry.singularities import _face_normal, _occ
    o = _occ()
    out = []
    ex = o["TopExp_Explorer"](_shape(shape), o["TopAbs_FACE"])
    while ex.More():
        face = o["TopoDS"].Face(ex.Current())
        ex.Next()
        s = o["BRepAdaptor_Surface"](face)
        typ = s.GetType()
        if typ == o["GeomAbs_Cylinder"]:
            r, ax = s.Cylinder().Radius(), s.Cylinder().Axis()
        elif typ == o["GeomAbs_Torus"]:
            r, ax = s.Torus().MinorRadius(), None
        else:
            continue
        u0, u1, v0, v1 = s.FirstUParameter(), s.LastUParameter(), s.FirstVParameter(), s.LastVParameter()
        schritt = min(r, schritt_max)
        lu = abs(u1 - u0) * (r if typ == o["GeomAbs_Cylinder"] else s.Torus().MajorRadius())
        lv = abs(v1 - v0) * (1.0 if typ == o["GeomAbs_Cylinder"] else r)
        nu = int(np.clip(math.ceil(lu / schritt), 2, 400)) + 1
        nv = int(np.clip(math.ceil(lv / schritt), 2, 400)) + 1
        uu, vv = np.meshgrid(np.linspace(u0, u1, nu), np.linspace(v0, v1, nv))
        P = np.array([[s.Value(u, v).X(), s.Value(u, v).Y(), s.Value(u, v).Z()] for u, v in zip(uu.ravel(), vv.ravel())])
        p = np.array([s.Value(0.5 * (u0 + u1), 0.5 * (v0 + v1)).X(), s.Value(0.5 * (u0 + u1), 0.5 * (v0 + v1)).Y(),
                      s.Value(0.5 * (u0 + u1), 0.5 * (v0 + v1)).Z()])
        nrm = _face_normal(o, face, p)
        if nrm is None:
            continue
        if ax is not None:
            a_pt = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
            a_dir = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
            rv = (p - a_pt) - np.dot(p - a_pt, a_dir) * a_dir
            konkav = float(np.dot(nrm, rv)) < 0
        else:
            tor = s.Torus()
            c = np.array([tor.Location().X(), tor.Location().Y(), tor.Location().Z()])
            zd = np.array([tor.Axis().Direction().X(), tor.Axis().Direction().Y(), tor.Axis().Direction().Z()])
            q = p - c
            ring = q - np.dot(q, zd) * zd
            ring = c + tor.MajorRadius() * ring / max(np.linalg.norm(ring), 1e-30)
            konkav = float(np.dot(nrm, p - ring)) < 0
        if konkav or alle:
            out.append((P, float(r), bool(konkav)))
    return out


def singulaere_stellen(auftrag, shapes, h):
    """Punkte an Singularitäten des Modells (Modellsystem), Abtastung etwa alle h/2: scharfe Innenkanten
    (singularities.concave_features), Ränder starrer Lager (support_edge_lines, Gleit-/Symmetrielager nur an
    schrägen Nachbarflächen, wie result_warnings) und Punkt-/Kantenlasten. Rückgabe: dict Art → (k, 3)."""
    from src.geometry.geometry_edit import ordered_faces
    from src.geometry.singularities import concave_features, support_edge_lines
    out = {"innenkante": [], "lagerkante": [], "punktlast": []}
    flaechen = []                                          # Programmnummer → (Bauteil, OCP-Fläche)
    for ti, s in enumerate(shapes):
        for f in ordered_faces(_shape(s)):
            flaechen.append((ti, f))
        for f in concave_features(s, h):
            if f["kind"] == "innenkante":
                out["innenkante"].append(np.asarray(f["points"], float))
    for rb in auftrag.randbedingungen:
        if not rb.aktiv:
            continue
        art = rb.art
        senkrecht = None
        if art in ("fest", "scharnier", "gelenk_punkt", "gelenk_achse"):
            senkrecht = False
        elif art == "gleitend":
            senkrecht = True
        elif art == "zylinder":
            lock = rb.optionen.get("cyl_lock")
            senkrecht = (lock is not None and len(lock) < 2)
        if senkrecht is not None:
            je_teil = {}
            for nr in rb.flaechen:
                if 0 <= nr < len(flaechen):
                    je_teil.setdefault(flaechen[nr][0], []).append(flaechen[nr][1])
            for ti, fl in je_teil.items():
                try:
                    out["lagerkante"] += [np.asarray(p, float) for p in
                                          support_edge_lines(shapes[ti], fl, h, skip_perpendicular=senkrecht)]
                except Exception as e:                       # noqa: BLE001 – Steuerung darf die Rechnung nie stoppen
                    print(f"Hinweis: Lagerrand nicht bestimmbar ({e})", flush=True)
        if art in ("punktlast", "kantenlast"):
            stelle = rb.optionen.get("load_point" if art == "punktlast" else "load_edge")
            if stelle is not None:
                out["punktlast"].append(np.atleast_2d(np.asarray(stelle, float)).reshape(-1, 3))
    return {k: (np.vstack(v) if v else np.zeros((0, 3))) for k, v in out.items()}


# ---------------------------------------------------------------------------------------------- Voxelergebnis
def _flaechenpunkte(face, abstand):
    """Punkte auf einer CAD-Fläche im Abstand ≤ `abstand` (Dreiecke der Oberfläche, je Dreieck baryzentrisch)."""
    from build123d import Face
    f = face if hasattr(face, "tessellate") else Face(face)
    v, t = f.tessellate(max(abstand / 4.0, 1e-4), 0.2)
    V = np.array([[p.X, p.Y, p.Z] for p in v], float)
    if not len(t):
        return V
    out = [V]
    for a, b, c in np.asarray(t, int):
        A, B, C = V[a], V[b], V[c]
        n = int(np.ceil(max(np.linalg.norm(B - A), np.linalg.norm(C - B), np.linalg.norm(A - C)) / abstand))
        if n <= 1:
            continue
        i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
        m = i + j <= n
        u, w = i[m] / n, j[m] / n
        out.append(A + np.outer(u, B - A) + np.outer(w, C - A))
    return np.vstack(out)


def flaechen_vorgaben(H, U, shapes, vorgaben, h_max, wachstum_global, ursprung, g):
    """Verfeinerung an gewählten Flächen (Code 12): je Vorgabe {"hashes", "h", "wachstum"} h an der Fläche, im Abstand d
    h + (wachstum − 1)·d (Kegel, höchstens h_max). Der allgemeine Übergang (Steuerung.wachstum) begrenzt danach weiter;
    ein langsamerer Übergang hier gibt eine breitere feine Zone. Rückgabe: Kennzahlen je Vorgabe (gefundene Flächen)."""
    from src.praezise.geometrie import face_hash
    faces = {}
    for s in shapes:
        for f in s.faces():
            faces.setdefault(face_hash(f), f)
    kenn = []
    for vg in vorgaben:
        h = float(vg.get("h") or 0.0)
        w = max(float(vg.get("wachstum") or wachstum_global), 1.01)
        gefunden = [faces[k] for k in vg.get("hashes") or [] if k in faces]
        kenn.append(dict(h=h, wachstum=w, flaechen=len(gefunden), fehlen=len(vg.get("hashes") or []) - len(gefunden)))
        if h <= 0 or not gefunden or h >= h_max:
            continue
        _kegel(H, U, np.vstack([_flaechenpunkte(f, min(g, h)) for f in gefunden]), h, w, h_max, 12, ursprung, g)
    return kenn


def _kegel(H, U, P, h, w, h_max, code, ursprung, g, r_max=None):
    """Feld an den Punkten P auf h, im Abstand d h + (w − 1)·d bis h_max (Kegel, höchstens bis r_max); geänderte Knoten
    bekommen `code`."""
    from scipy.spatial import cKDTree
    n = np.array(H.shape)
    R = (h_max - h) / (w - 1.0)
    if r_max is not None:
        R = min(R, float(r_max))
    lo = np.clip(np.floor((P.min(axis=0) - R - ursprung) / g).astype(int), 0, n - 1)
    hi = np.clip(np.ceil((P.max(axis=0) + R - ursprung) / g).astype(int), 0, n - 1)
    ax = [np.arange(lo[a], hi[a] + 1) for a in range(3)]
    idx = np.stack(np.meshgrid(*ax, indexing="ij"), axis=-1).reshape(-1, 3)
    d, _ = cKDTree(P).query(ursprung + g * idx, distance_upper_bound=R)
    ok = np.isfinite(d)
    wert = h + (w - 1.0) * d[ok]
    lin = _gitter_zu(idx[ok], H.shape)
    flach, u = H.reshape(-1), U.reshape(-1)
    neu = wert < flach[lin]
    flach[lin[neu]] = wert[neu]
    u[lin[neu]] = code


def _rundung_aussen(face, form, r):
    """EX6: True, wenn die Rundung `face` (Radius r) eine Außenrundung des Körpers `form` ist – ihr Krümmungsmittelpunkt
    (Flächenpunkt − r·Außennormale) liegt im Material (Kantenrundung einer Außenkante; Innenrundungen: konkave_radien)."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN
    P, N = _punkte_normalen(face, max(r / 2.0, 1e-3), form)
    if not len(P):
        return False
    i = int(np.argmin(np.linalg.norm(P - P.mean(axis=0), axis=1)))      # Flächenmitte (nicht am Rand des Körpers)
    m = P[i] - 0.9 * r * N[i]
    return BRepClass3d_SolidClassifier(form, gp_Pnt(*map(float, m)), 1e-9).State() == TopAbs_IN


def _weg_relativ(auftrag, teil, gegen):
    """EX6: größter Weg (mm, Vektor) des Bauteils `teil` gegenüber `gegen` aus den Wegvorgaben (Vektor × größter
    Schrittfaktor; bewegt eine Vorgabe beide oder keins, zählt sie nicht). Nullvektor ohne Wegvorgabe."""
    from src.bc_arten import schritt_faktor
    from src.praezise.vorlauf import _wegvorgaben
    n = len(auftrag.lastschritte)
    w = np.zeros(3)
    for t, v, bc in _wegvorgaben(auftrag):
        if v.size != 3 or (teil in t) == (gegen in t):
            continue
        f = max((abs(float(schritt_faktor(bc, k, n))) for k in range(1, n + 1)), default=1.0)
        w += (1.0 if teil in t else -1.0) * v * f
    return w


def _gleitstreifen(Pr, weg, P, rand, such, N=None):
    """EX6: Punkte P (Gegenseite, Außennormalen N) im Streifen, über den die Rundung (Punkte Pr) beim Weg `weg` gleitet:
    entlang des Wegs von der Rundung bis Rundung + Weg (± rand), quer dazu innerhalb der Länge der Rundung (± rand), in
    der dritten Richtung – dort biegt das Gegenstück aus, die Lage hängt von der Verformung ab – im Suchabstand. Mit N
    zusätzlich: die Rundung liegt irgendwo auf dem Weg VOR dem Punkt (ohne den Anteil der dritten Richtung; Stirnfläche
    hinter der Rundung, von der sie weggleitet: nein)."""
    L = float(np.linalg.norm(weg))
    d = weg / L if L > 1e-9 else None
    c = Pr.mean(axis=0)
    Q = Pr - c
    if d is not None:
        Q = Q - np.outer(Q @ d, d)
    e = np.linalg.svd(Q, full_matrices=False)[2][0]           # Längsrichtung der Rundung (größte Ausdehnung quer zum Weg)
    if d is None:
        d = np.linalg.svd(Q - np.outer(Q @ e, e), full_matrices=False)[2][0]
    q = np.cross(d, e)
    q /= max(np.linalg.norm(q), 1e-12)
    s_r, t_r = (Pr - c) @ d, (Pr - c) @ e
    s, t, u = (P - c) @ d, (P - c) @ e, (P - c) @ q
    m = ((s >= s_r.min() - rand) & (s <= s_r.max() + L + rand) & (t >= t_r.min() - rand) & (t <= t_r.max() + rand)
         & (np.abs(u) <= such))
    if N is not None:
        Nt = N - np.outer(N @ q, q)                            # Normale ohne die Ausbiegerichtung
        vorn = (Pr @ Nt.T).max(axis=0) + np.maximum(0.0, Nt @ weg) - np.einsum("ij,ij->i", P, Nt)
        m &= vorn >= -0.25 * rand
    return m


RUNDUNG_WACHSTUM = 2.0     # EX6: Übergang direkt an der Kontaktrundung (V8/V9 mit 2,0 gerechnet)


def kontakt_rundungen(auftrag, shapes, H, U, kk, st, h_max, h_min, ursprung, g):
    """EX6 (N198): Außenrundungen unter den Kontaktflächen eines Paars (kontakt_groessen: fl_a/fl_b, „rundungen“) mit Radius
    r: h_r = max(r/kontakt_rundung_teiler, h_min) an der Rundung (Übergang danach mit Steuerung.wachstum), wenn h_r feiner ist als
    die Kontaktgröße dieser Seite; die der Rundung zugewandten Kontaktflächen der Gegenseite (Normalen gegeneinander,
    n₁·n₂ < −0,3, im Suchabstand) gegen_faktor·h_r (Übergang wie das Feld). Code 13. Rückgabe: Kennzahlen je Rundung."""
    out = []
    if not st.kontakt_rundung_teiler or not kk or not kk.get("paare"):
        return out
    from scipy.spatial import cKDTree
    from src.praezise.vernetzer import _ocp_flaechen
    teile = [{"form": _shape(s)} for s in shapes]
    occ = {f["nummer"]: (f["occ"], f["bauteil"]) for f in _ocp_flaechen(teile)}
    for p in kk["paare"].values():
        fl = {"a": list(p.get("fl_a") or []), "b": list(p.get("fl_b") or [])}
        for nr in p.get("rundungen") or []:
            if nr not in occ:
                continue
            s_ = "a" if nr in fl["a"] else "b"
            gegen = "b" if s_ == "a" else "a"
            h_seite = float(p["h_neben"] if p.get("neben") == s_ else p["h_haupt"])
            face, teil = occ[nr]
            form = teile[teil]["form"]
            r = flaeche_kennwerte(face)[2]
            if not math.isfinite(r):
                continue
            h_r = max(r / float(st.kontakt_rundung_teiler), h_min)
            if h_r >= h_seite or not _rundung_aussen(face, form, r):
                continue
            Pr, Nr = _punkte_normalen(face, min(g, h_r), form)
            # Kegel nur bis 3 Gitterschritte (den Übergang weiter außen macht `uebergang`) – bis h_max kostete er bei P18
            # (Gitter 0,064 mm) Minuten; der Kegel selbst (nicht h an allen Knoten im Abstand g) hält die Knoten neben der
            # Fläche gröber: 139 000 statt 205 000 FHG am Beispiel
            _kegel(H, U, Pr, h_r, RUNDUNG_WACHSTUM, h_max, 13, ursprung, g, r_max=3.0 * g)
            k = dict(flaeche=int(nr), seite=s_, radius=round(r, 4), h=round(h_r, 4), gegen=[])
            h_g = float(st.kontakt_rundung_gegen_faktor) * h_r
            if h_g > 0 and h_g < h_max:
                sel = np.linspace(0, len(Pr) - 1, min(len(Pr), 200)).astype(int)     # Prüfung „zugewandt“: 200 Punkte genügen
                baum = cKDTree(Pr[sel])
                Nr_ = Nr[sel]
                such = float(p.get("such") or 0.0)
                for ng in fl[gegen]:
                    if ng not in occ or ng in (p.get("rundungen") or []):
                        continue
                    Pg, Ng = _punkte_normalen(occ[ng][0], max(h_g, such / 20.0), teile[occ[ng][1]]["form"])
                    if not len(Pg):
                        continue
                    zu = False
                    for i, js in enumerate(baum.query_ball_point(Pg, such)):
                        if js and np.any(Nr_[np.asarray(js)] @ Ng[i] < -0.3):
                            zu = True
                            break
                    if not zu:
                        continue
                    weg = _weg_relativ(auftrag, teil, occ[ng][1])
                    Pf, Nf = _punkte_normalen(occ[ng][0], min(g, h_g), teile[occ[ng][1]]["form"])
                    m = _gleitstreifen(Pr[sel], weg, Pf, 2.0 * h_g, such, Nf)
                    if m.any():
                        _kegel(H, U, Pf[m], h_g, max(float(st.wachstum), 1.01), h_max, 13, ursprung, g, r_max=3.0 * g)
                        k["gegen"].append(int(ng))
                        k["gegen_mm2"] = round(k.get("gegen_mm2", 0.0) + float(m.mean()) * flaeche_kennwerte(occ[ng][0])[0], 3)
                        k["weg"] = [round(float(x), 4) for x in weg]
                k["h_gegen"] = round(h_g, 4)
            out.append(k)
    return out


def _punkte_normalen(face, abstand, form):
    """Punkte auf einer CAD-Fläche (Abstand ≤ `abstand`) mit Außennormale des Körpers `form` (Dreiecke der Oberfläche;
    die Richtung wird je Fläche an einem Punkt mit dem Körper geprüft und notfalls umgedreht)."""
    from build123d import Face
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.gp import gp_Pnt
    from OCP.TopAbs import TopAbs_IN
    f = face if hasattr(face, "tessellate") else Face(face)
    v, t = f.tessellate(max(abstand / 4.0, 1e-4), 0.2)
    V = np.array([[p.X, p.Y, p.Z] for p in v], float)
    T = np.asarray(t, int)
    if not len(T):
        return np.zeros((0, 3)), np.zeros((0, 3))
    nrm = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
    flaeche = np.linalg.norm(nrm, axis=1)
    nrm = nrm / np.maximum(flaeche, 1e-300)[:, None]
    k = int(np.argmax(flaeche))
    eps = 1e-3 * max(float(np.sqrt(flaeche[k])), 1e-3)
    pr = V[T[k]].mean(axis=0) + eps * nrm[k]
    if BRepClass3d_SolidClassifier(form, gp_Pnt(*map(float, pr)), 1e-9).State() == TopAbs_IN:
        nrm = -nrm
    P, N = [], []
    for j, (ia, ib, ic) in enumerate(T):
        A, B, C = V[ia], V[ib], V[ic]
        m = max(1, int(np.ceil(max(np.linalg.norm(B - A), np.linalg.norm(C - B), np.linalg.norm(A - C)) / abstand)))
        i_, k_ = np.meshgrid(np.arange(m + 1), np.arange(m + 1), indexing="ij")
        sel = i_ + k_ <= m
        u, w = i_[sel] / m, k_[sel] / m
        P.append(A + np.outer(u, B - A) + np.outer(w, C - A))
        N.append(np.repeat(nrm[j][None], len(u), axis=0))
    return np.vstack(P), np.vstack(N)


# EX2 (Punkt 0): Kontaktnetz aus der Geometrie. Exact Grob rechnete enge Spiele falsch (Welle/Buchse 0,05 mm +2,5 %, Spindel
# Tr 16×4 0,1 mm +47 %, lange Mutter +114 %); dasselbe Grob-Netz mit 1,0 mm nur an den Kontaktflächen: +0,6 % / +0,9 %
# (Doku 33 „EX2“). Nebenseite h ≤ √(SEHNE·r·s) – mit Hauptseite 2·h liegt der Sehnenfehler ihrer ebenen Teildreiecke
# (Kante h, CalculiX teilt das Tri6 der Hauptseite) bei h²/(8r) = s/4 – und h ≤ Flächenbreite/BREITE_ELEMENTE (Gewindeflanke
# 2·A/Umfang = 1,34 mm: 1,5 Elemente quer → 0,89 mm; 2,5 quer gab 0,54 mm und 284 000 FHG, die Zahnwelle 0,76 mm und
# 256 000 FHG, obwohl sie mit Grob schon stimmte); nie feiner als h_ort/KONTAKT_FEINSTE (Rechenzeit). Ist das Netz gröber
# als diese Grenze (Größe von Hand, Obergrenze der Freiheitsgrade), meldet der Vernetzer es (kontakt_hinweise).
KONTAKT_SEHNE = 2.0
KONTAKT_BREITE_ELEMENTE = 1.5
KONTAKT_FEINSTE = 8.0
KONTAKT_BREITE_ANTEIL = 0.1     # nur Flächen ab 10 % der größten Kontaktfläche der Seite zählen (Fasen, kleine Ränder nicht)
# EX2 Nachtest: Kantenrundungen zählen nicht – P18 Schnapphaken (Block-Rundungen r 0,2 mm, 1,26 mm² = 11 % der größten
# Fläche) setzte das Kontaktnetz auf die Untergrenze 0,19 mm (72 477 statt 25 860 FHG, test_nz1/test_xs1 rot). Rundung =
# Teilzylinder bzw. Torus mit Öffnungswinkel ≤ RUNDUNG_WINKEL und Radius kleiner als die Breite der größten Fläche der Seite.
# Ohne Sehnenkriterium (kein Spiel an gekrümmten Flächen) bleibt das Kontaktnetz wie vor EX2 (Breite allein begrenzt nicht).
RUNDUNG_WINKEL = 2.0 * math.pi / 3.0


def flaeche_kennwerte(face):
    """EX2: (Inhalt mm², Breite 2·A/Umfang mm, kleinster Krümmungsradius mm oder inf) einer OCP-Fläche (Krümmung an 5×5
    Punkten des Parameterbereichs)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.BRepTools import BRepTools
    from OCP.GProp import GProp_GProps
    pa, pl = GProp_GProps(), GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, pa)
    BRepGProp.LinearProperties_s(face, pl)
    A, U = float(pa.Mass()), float(pl.Mass())
    k_max = 0.0
    try:
        s = BRepAdaptor_Surface(face)
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        lp = BRepLProp_SLProps(s, 2, 1e-7)
        for u in np.linspace(u0, u1, 7)[1:-1]:
            for v in np.linspace(v0, v1, 7)[1:-1]:
                lp.SetParameters(float(u), float(v))
                if lp.IsCurvatureDefined():
                    k_max = max(k_max, abs(lp.MaxCurvature()), abs(lp.MinCurvature()))
    except Exception:                                    # noqa: BLE001 – ohne Krümmung gilt nur die Breite
        k_max = 0.0
    return A, (2.0 * A / U if U > 0 else math.inf), (1.0 / k_max if k_max > 1e-9 else math.inf)


def rundungsform(face):
    """EX2: True, wenn die Fläche ein Teilzylinder bzw. Torusstück mit Öffnungswinkel ≤ RUNDUNG_WINKEL ist (Form einer
    Kantenrundung; ob sie klein ist, entscheidet _kontakt_geometrie über den Radius)."""
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        from OCP.BRepTools import BRepTools
        from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus
        typ = BRepAdaptor_Surface(face).GetType()
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    except Exception:                                    # noqa: BLE001 – unbekannt: keine Rundung
        return False
    if typ == GeomAbs_Cylinder:
        return abs(u1 - u0) <= RUNDUNG_WINKEL
    if typ == GeomAbs_Torus:
        return abs(v1 - v0) <= RUNDUNG_WINKEL
    return False


def spiel_aus_geometrie(faces_a, faces_b, such):
    """EX2: kleinster Abstand > 0 zwischen den Kontaktflächen beider Seiten (CAD, BRepExtrema) bis zum Suchabstand – das
    Anfangsspiel; Flächen, die sich berühren (Abstand ≈ 0), zählen nicht. None, wenn es kein solches Paar gibt."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    best = None
    for fa in faces_a:
        for fb in faces_b:
            try:
                d = BRepExtrema_DistShapeShape(fa, fb)
                if not d.IsDone():
                    continue
                v = float(d.Value())
            except Exception:                            # noqa: BLE001
                continue
            if 1e-4 < v <= such and (best is None or v < best):
                best = v
    return best


def _kontakt_geometrie(fl, occ, such):
    """EX2: Grenze der Kontakt-Netzgröße aus der Geometrie eines Paars. fl = {"a": [Flächen], "b": [...]}, occ = {Nummer:
    (OCP-Fläche, Bauteil)}. Rückgabe {"spiel", "radius", "breite", "h_geometrie"} (Werte None, wenn nicht bestimmbar)."""
    kw = {s_: {nr: flaeche_kennwerte(occ[nr][0]) for nr in fl[s_] if nr in occ} for s_ in ("a", "b")}
    breite, radius, rundungen = math.inf, math.inf, []
    for s_ in ("a", "b"):
        if not kw[s_]:
            continue
        a_max, b_gross = max((v[0], v[1]) for v in kw[s_].values())   # Inhalt und Breite der größten Fläche
        for nr, (A, b, r) in kw[s_].items():
            if r < b_gross and rundungsform(occ[nr][0]):    # Kantenrundung: zählt nicht (P18)
                rundungen.append(nr)
                continue
            if A >= KONTAKT_BREITE_ANTEIL * a_max:
                breite, radius = min(breite, b), min(radius, r)
    spiel = spiel_aus_geometrie([occ[nr][0] for nr in kw["a"]], [occ[nr][0] for nr in kw["b"]], such) \
        if kw["a"] and kw["b"] else None
    grenzen = []
    if spiel is not None and math.isfinite(radius):     # nur bei Spiel an gekrümmten Flächen (Sehnenfehler)
        grenzen.append(math.sqrt(KONTAKT_SEHNE * radius * spiel))
        if math.isfinite(breite):
            grenzen.append(breite / KONTAKT_BREITE_ELEMENTE)
    return dict(spiel=spiel, radius=None if not math.isfinite(radius) else radius,
                breite=None if not math.isfinite(breite) else breite, rundungen=sorted(rundungen),
                h_geometrie=min(grenzen) if grenzen else None)


def kontakt_groessen(auftrag, shapes, H, maske, ursprung, g, st, h_max, diag, ursache=None):
    """Netzgröße an den Kontaktflächen (UA2, U35; Doku 51 § 10.1 Nr. 2). Kandidaten wie der Vernetzer (Flächen näher als
    der Suchabstand an der Gegenseite). Kontaktflächen je Seite: von Hand (`Kontaktpaar.flaechen_a` und `flaechen_b` vor
    dem Vernetzen gefüllt, UA6) oder automatisch die einander ZUGEWANDTEN Kandidaten (ein Punkt der Fläche hat im
    Suchabstand einen Punkt der Gegenseite vor sich mit entgegengesetzter Normale, n₁·n₂ < −0,3) – ganz, nicht nur die
    erste Kontaktstelle der Startstellung (beim Einschnappen kommen weitere Flächen in Kontakt). Örtliche Größe h_ort =
    Median des Felds auf diesen Flächen. Nebenseite (Auftrag `neben`, sonst die kleinere Kontaktfläche – wie
    kontakt.paare die feinere wählt): h = h_ort/kontakt_teiler bzw. kontakt_h von Hand; Hauptseite
    min(kontakt_haupt_faktor·h, h_ort der Hauptseite). Rückgabe {"h_k", "haupt_faktor", "von_hand", "paare": {Index:
    {"neben", "h_neben", "h_haupt", "h_ort_a", "h_ort_b", "fl_a", "fl_b", "wahl", "kontaktzone"}}}.
    EX1/E4: liegt die Nebenseite schon in der Kontaktzone aus dem Rapid-Ergebnis (`ursache` = 5, Kontaktbreite/
    kontakt_elemente), ist das Feld dort bereits die Kontaktgröße – kein zweites Teilen durch kontakt_teiler."""
    kenn = dict(h_k=float(st.kontakt_h) if st.kontakt_h else None, haupt_faktor=float(st.kontakt_haupt_faktor),
                von_hand=bool(st.kontakt_h), paare={})
    if not (st.kontakt_h or st.kontakt_teiler) or not any(k.art != "bonded" for k in auftrag.kontakte):
        return kenn
    from scipy.spatial import cKDTree
    from src.praezise.vernetzer import NetzFehler, _ocp_flaechen, kontakt_kandidaten
    teile = [{"form": _shape(s)} for s in shapes]
    try:
        kandidaten = kontakt_kandidaten(auftrag, teile, diag)
    except NetzFehler:                                   # der Vernetzer meldet es mit Abhilfe
        return kenn
    occ = {f["nummer"]: (f["occ"], f["bauteil"]) for f in _ocp_flaechen(teile)}
    inhalt = {f.nummer: float(f.inhalt or 0.0) for f in auftrag.flaechen}
    n = np.array(H.shape)
    Hm = np.where(maske, H, np.inf) if maske is not None else H
    abstand = max(g, diag / 150.0)

    def h_an(P):
        q = np.clip(np.round((P - ursprung) / g).astype(int), 0, n - 1)
        W = []
        for d in np.ndindex(3, 3, 3):                    # Materialknoten der 3³-Umgebung (Punkt liegt auf dem Rand)
            qq = np.clip(q + np.array(d) - 1, 0, n - 1)
            W.append(Hm[qq[:, 0], qq[:, 1], qq[:, 2]])
        W = np.where(np.isfinite(W), W, np.nan)
        ok = np.isfinite(W).any(axis=0)
        return np.nanmedian(W[:, ok], axis=0)          # Median, nicht Minimum: eine feine Kante daneben zählt nicht

    def zone_anteil(P):
        """EX1/E4: Anteil der Punkte, deren 3³-Umgebung einen Materialknoten der Kontaktzone (Ursache 5) enthält."""
        if ursache is None or not len(P):
            return 0.0
        q = np.clip(np.round((P - ursprung) / g).astype(int), 0, n - 1)
        z = np.zeros(len(P), bool)
        for d in np.ndindex(3, 3, 3):
            qq = np.clip(q + np.array(d) - 1, 0, n - 1)
            m = ursache[qq[:, 0], qq[:, 1], qq[:, 2]] == 5
            if maske is not None:
                m &= maske[qq[:, 0], qq[:, 1], qq[:, 2]]
            z |= m
        return float(z.mean())

    def punkte(nr):
        if nr not in pn and nr in occ:
            pn[nr] = _punkte_normalen(occ[nr][0], abstand, teile[occ[nr][1]]["form"])
        return pn.get(nr, (np.zeros((0, 3)), np.zeros((0, 3))))
    hk_alle = []
    for kd in kandidaten:
        k = auftrag.kontakte[int(kd["index"])]
        pn = {}
        abstand = max(g, diag / 150.0, 0.25 * float(kd["such"]))     # Abtastung: Suchabstand 5 mm → 1,25 mm
        if k.flaechen_a and k.flaechen_b:
            fl, wahl = {"a": sorted(int(x) for x in k.flaechen_a), "b": sorted(int(x) for x in k.flaechen_b)}, "von Hand"
        else:
            fl, wahl = {}, "zugewandt"
            for s_, gegen in (("a", "b"), ("b", "a")):
                Pg = np.vstack([punkte(nr)[0] for nr in kd[gegen]])
                Ng = np.vstack([punkte(nr)[1] for nr in kd[gegen]])
                baum = cKDTree(Pg)
                fl[s_] = []
                for nr in kd[s_]:
                    P, N = punkte(nr)
                    for i, js in enumerate(baum.query_ball_point(P, kd["such"] + abstand)):
                        if not js:
                            continue
                        js = np.asarray(js)
                        vorn = (Pg[js] - P[i]) @ N[i] >= -0.5 * abstand
                        if np.any(vorn & (Ng[js] @ N[i] < -0.3)):
                            fl[s_].append(nr)
                            break
                if not fl[s_]:
                    fl[s_] = list(kd[s_])
        ort, zone = {}, {}
        for s_ in ("a", "b"):
            P = [punkte(nr)[0] for nr in fl[s_]]
            P = [x for x in P if len(x)]
            werte = h_an(np.vstack(P)) if P else np.zeros(0)
            ort[s_] = float(np.median(werte)) if len(werte) else float(h_max)
            zone[s_] = zone_anteil(np.vstack(P)) if P else 0.0
        from src.praezise.kontakt import neben_regel
        neben = neben_regel(auftrag, k)               # EX1/E6: dieselbe Nebenseite wie die Rechnung (kontakt.paare)
        if neben not in ("a", "b"):
            neben = "a" if sum(inhalt.get(x, 0.0) for x in fl["a"]) <= sum(inhalt.get(x, 0.0) for x in fl["b"]) else "b"
        gegen = "b" if neben == "a" else "a"
        def kontakt_h(s_):                           # Kontaktgröße einer Seite (in der Rapid-Kontaktzone schon fein)
            if zone[s_] >= KONTAKTZONE_ANTEIL:           # NZ1: das Feld trägt dort die Hauptseitengröße (Faktor ≥ 1)
                return ort[s_] / max(1.0, float(st.kontakt_haupt_faktor))
            return ort[s_] / float(st.kontakt_teiler)
        # EX1/E6: die Nebenseite ist nie gröber als die Gegenseite – sonst drückt deren feine Kante zwischen den Knoten der
        # Nebenseite durch (P18-Referenz, starrer Block fein, Haken 1,14 mm)
        h_n = float(st.kontakt_h) if st.kontakt_h else min(kontakt_h(neben), kontakt_h(gegen))
        geo = _kontakt_geometrie(fl, occ, float(kd["such"]))    # EX2: Spiel, Krümmung, Flächenbreite (Kopf von flaeche_kennwerte)
        if geo.get("h_geometrie") is not None:
            geo["h_geometrie"] = max(geo["h_geometrie"], min(ort.values()) / KONTAKT_FEINSTE)
            if not st.kontakt_h:                     # von Hand bleibt von Hand (gröber → Hinweis des Vernetzers)
                h_n = min(h_n, geo["h_geometrie"])
        h_h = min(float(st.kontakt_haupt_faktor) * h_n, ort[gegen], float(h_max))
        kenn["paare"][str(kd["index"])] = dict(neben=neben, h_neben=h_n, h_haupt=h_h, h_ort_a=ort["a"], h_ort_b=ort["b"],
                                               fl_a=fl["a"], fl_b=fl["b"], wahl=wahl,
                                               kontaktzone=round(zone[neben], 3), such=float(kd["such"]),
                                               flaeche_neben=float(sum(inhalt.get(x, 0.0) for x in fl[neben])), **geo)
        hk_alle.append(h_n)
    if hk_alle and kenn["h_k"] is None:
        kenn["h_k"] = float(min(hk_alle))
    return kenn


def voxelkante(rahmen):
    """Voxelkante je Achse aus den Knotenkoordinaten (kleinster regelmäßiger Abstand)."""
    p = np.empty(3)
    for a in range(3):
        d = np.diff(np.unique(np.round(rahmen[:, a], 9)))
        d = d[d > 1e-9]
        p[a] = float(np.median(d[d < 1.5 * d.min()])) if len(d) else 1.0
    return p


ACHSEN_DIAG = [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (1, 0, 1), (1, 0, -1), (0, 1, 1), (0, 1, -1)]
SECHS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def _verschoben(A, o, r):
    """Kernbereich von A (Rand r Zellen je Achse) um o Zellen verschoben (Sicht, keine Kopie)."""
    return A[tuple(slice(r + int(oa), A.shape[a] - r + int(oa)) for a, oa in enumerate(o))]


def voxel_zellen(vox, st, h_max, singular, re_teil=None):
    """Größen aus dem Voxelergebnis auf einem dichten Zellgitter (Gitterrahmen): eine Zelle = k³ Voxelknoten (k = 1,
    bei großen Modellen mehr, damit der Hüllquader höchstens `zellen_max` Zellen hat). Alle Differenzen als
    Verschiebungen ganzer Felder (keine Nachbarsuche je Knoten).
    Rückgabe dict: punkte (z, 3) Modellsystem (Mittel der Voxelknoten), h, u (Ursache), J (|∇σ| MPa/mm), vm (größte
    Von-Mises-Spannung der Zelle), kante (mm), zelle (Zelle je Voxelknoten), kenn (Kennzahlen)."""
    from scipy import ndimage
    from scipy.spatial import cKDTree
    t0 = time.perf_counter()
    pitch = np.asarray(vox.pitch if vox.pitch is not None else voxelkante(vox.rahmen), float)
    pm = float(pitch.max())
    R = np.asarray(vox.rahmen, float)
    box = np.rint((R.max(axis=0) - R.min(axis=0)) / pitch) + 1
    k = max(1, int(math.ceil((float(np.prod(box)) / st.zellen_max) ** (1 / 3) - 1e-9)))
    kante = pitch * k
    km = float(kante.max())
    rz = 2                                                # Rand des dichten Gitters in Zellen
    ijk = np.rint((R - R.min(axis=0)) / pitch).astype(np.int64) // k
    form = tuple(int(v) for v in ijk.max(axis=0) + 1 + 2 * rz)
    lin = np.ravel_multi_index(tuple((ijk + rz).T), form)
    anzahl = np.bincount(lin, minlength=int(np.prod(form)))
    zl = np.flatnonzero(anzahl)                           # besetzte Zellen (C-Reihenfolge = Kernbereich-Reihenfolge)
    nz = len(zl)
    nummer = np.full(int(np.prod(form)), -1, np.int64)
    nummer[zl] = np.arange(nz)
    zelle = nummer[lin]
    c = anzahl[zl].astype(np.float64)

    def mittel(w):
        return np.bincount(zelle, weights=w, minlength=nz) / c
    vm_k = np.asarray(vox.vm, float)
    P = np.stack([mittel(np.asarray(vox.punkte, float)[:, a]) for a in range(3)], axis=1)
    S = np.stack([mittel(np.asarray(vox.spannung, float)[:, a]) for a in range(6)], axis=1)
    vm = np.zeros(nz)
    np.maximum.at(vm, zelle, vm_k)
    nahe_sing = np.zeros(nz, bool)
    if singular is not None and len(singular):
        d, _ = cKDTree(singular).query(P, distance_upper_bound=st.singular_abstand * pm + 0.5 * km)
        nahe_sing = np.isfinite(d)
    rest = vm[~nahe_sing] if (~nahe_sing).any() else vm
    s_max = float(np.nanmax(rest)) if len(rest) else 0.0
    if vox.sigma_bezug:                                  # EX1/E4: Bezug aus dem Verlauf (nur größer, nie kleiner)
        s_max = max(s_max, float(vox.sigma_bezug))
    kenn = dict(sigma_bezug_verlauf=vox.sigma_bezug, sigma_max=float(np.nanmax(vm_k)) if len(vm_k) else 0.0, sigma_max_ohne_sing=s_max,
                knoten_singular=int(nahe_sing.sum()), voxelkante=[float(v) for v in pitch], zelle_voxel=k,
                zellen=int(nz))
    h = np.full(nz, h_max)
    u = np.zeros(nz, np.int8)
    J = np.zeros(nz)
    aus = dict(punkte=P, h=h, u=u, J=J, vm=vm, kante=km, zelle=zelle, kenn=kenn)
    if s_max <= 0:
        return aus

    def setze(hk, code):
        neu = hk < h
        h[neu] = hk[neu]
        u[neu] = code

    def dicht(werte, leer=0.0):
        A = np.full(form + np.shape(werte)[1:], leer, np.float64)
        A.reshape((-1,) + np.shape(werte)[1:])[zl] = werte
        return A

    # 1 Spannungshöhe (Formel 1.3)
    sb = np.full(nz, s_max)
    if re_teil is not None and vox.teil is not None:
        teil = np.zeros(nz, np.int64)
        np.maximum.at(teil, zelle, np.asarray(vox.teil, np.int64))
        re = np.asarray([re_teil.get(int(t)) or np.inf for t in range(int(teil.max()) + 1)])
        sb = np.minimum(sb, re[teil])
    h_s = st.faktor_spannung * h_max
    if h_s < h_max:
        x = np.clip(1.0 - vm / (st.alpha * sb), 0.0, 1.0) ** st.p
        setze(h_s + (h_max - h_s) * x, 1)
    besetzt = anzahl.reshape(form) > 0
    B = _verschoben(besetzt, (0, 0, 0), rz)
    Sd = dicht(S)
    # Spannungskomponenten leicht mitteln (Treppe der Randzellen)
    bf = besetzt.astype(np.float64)
    for _ in range(int(st.glaettung)):
        summe = _verschoben(Sd, (0, 0, 0), rz).copy()
        zahl = _verschoben(bf, (0, 0, 0), rz).copy()
        for o in SECHS:
            summe += _verschoben(Sd, o, rz)
            zahl += _verschoben(bf, o, rz)
        _verschoben(Sd, (0, 0, 0), rz)[...] = np.where(B[..., None], summe / np.maximum(zahl, 1.0)[..., None], 0.0)
    Sk = _verschoben(Sd, (0, 0, 0), rz)
    # 2 Krümmung des Spannungsfelds (zweite Differenz entlang der 3 Achsen und 6 Flächendiagonalen)
    bezug = np.maximum(np.minimum(vm, s_max), st.bezug_anteil * s_max)
    if k > 1:
        # Randzellen sind nur teilweise mit Voxeln besetzt: das Mittel gilt am Schwerpunkt, nicht in der Zellmitte →
        # Wert in die Zellmitte verschieben (Gradient aus den 6 Nachbarn, kleinste Quadrate; exakt für lineare Felder)
        Rm = np.stack([mittel(R[:, a]) for a in range(3)], axis=1)
        Sz = Sd.reshape(-1, 6)[zl]
        schritt = np.array([form[1] * form[2], form[2], 1], np.int64)
        A = np.zeros((nz, 3, 3))
        r_ = np.zeros((nz, 3, 6))
        for o in SECHS:
            j = nummer[zl + int(schritt @ np.asarray(o))]
            m = j >= 0
            dx = Rm[j[m]] - Rm[m]
            A[m] += dx[:, :, None] * dx[:, None, :]
            r_[m] += dx[:, :, None] * (Sz[j[m]] - Sz[m])[:, None, :]
        A += np.eye(3) * (1e-9 * km * km)
        G = np.linalg.solve(A, r_)                                           # (z, 3, 6)
        idx = np.stack(np.unravel_index(zl, form), axis=1) - rz              # Zellindex
        mitte = R.min(axis=0) + pitch * (idx * k + 0.5 * (k - 1))
        Sd.reshape(-1, 6)[zl] = Sz + np.einsum("za,zac->zc", mitte - Rm, G)
    K = np.full(B.shape, np.nan)
    for o in ACHSEN_DIAG:
        om = tuple(-v for v in o)
        m = B & _verschoben(besetzt, o, rz) & _verschoben(besetzt, om, rz)
        L2 = float(np.sum((np.asarray(o) * kante) ** 2))
        D = np.abs(_verschoben(Sd, o, rz) - 2.0 * Sk + _verschoben(Sd, om, rz)).max(axis=-1) / L2
        K = np.where(m, np.fmax(K, D), K)
    Kz = K[B]
    with np.errstate(divide="ignore", invalid="ignore"):
        hk = np.where(Kz > 0, np.sqrt(8.0 * st.fehlerziel * bezug / np.maximum(Kz, 1e-300)),
                      np.where(np.isnan(Kz), np.nan, np.inf))
    if np.isnan(hk).any():                                # Zellen ohne volle Differenz (Rand): Wert der Nachbarn
        Hd = dicht(hk, np.nan)
        for _ in range(2):
            Hk = _verschoben(Hd, (0, 0, 0), rz)
            fehlt = B & np.isnan(Hk)
            if not fehlt.any():
                break
            Hn = np.full(B.shape, np.nan)
            for o in SECHS:
                Hn = np.fmin(Hn, _verschoben(Hd, o, rz))
            Hk[fehlt] = Hn[fehlt]
        hk = Hd.reshape(-1)[zl].astype(np.float64)
    hk = np.where(np.isnan(hk), np.inf, hk)
    kenn["kruemmung_max"] = float(np.max(8.0 * st.fehlerziel * bezug / np.maximum(hk, 1e-30) ** 2))
    setze(hk, 2)
    # Sprung zwischen Zellen = Betrag des Spannungsgradienten (größte Komponente); Biegeanzeiger der Wände
    Jd = np.zeros(B.shape)
    for o in SECHS:
        m = B & _verschoben(besetzt, o, rz)
        g = np.abs(_verschoben(Sd, o, rz) - Sk).max(axis=-1) / float(np.abs(np.asarray(o) * kante).sum())
        Jd = np.where(m, np.maximum(Jd, g), Jd)
    J[:] = Jd[B]
    # 3 Sprung zwischen Zellen als Größenanforderung (Entwicklung)
    if st.sprung:
        with np.errstate(divide="ignore"):
            setze(np.where(J > 0, st.sprung * s_max / np.maximum(J, 1e-300), np.inf), 3)
    # Untergrenze an den Singularitäten (Terme 1–3)
    if nahe_sing.any():
        h_sing = st.singular_faktor * pm
        m = nahe_sing & (h < h_sing) & (u >= 1) & (u <= 3)
        h[m], u[m] = h_sing, 8
    # 4 Verformung (Drehung/Dehnung groß)
    if vox.verschiebung is not None:
        Ud = dicht(np.stack([mittel(np.asarray(vox.verschiebung, float)[:, a]) for a in range(3)], axis=1))
        Uk = _verschoben(Ud, (0, 0, 0), rz)
        Gd = np.zeros(B.shape)
        for o in SECHS[::2]:
            m = B & _verschoben(besetzt, o, rz)
            g = np.linalg.norm(_verschoben(Ud, o, rz) - Uk, axis=-1) / float(np.abs(np.asarray(o) * kante).sum())
            Gd = np.where(m, np.maximum(Gd, g), Gd)
        setze(np.where(Gd[B] > st.dehnung_gross, 0.5 * h_max, np.inf), 4)
    kenn["zeit_voxel_s"] = time.perf_counter() - t0
    return aus


def voxel_anforderungen(vox, st, h_max, singular, re_teil=None):
    """Größen je Voxelknoten aus dem Voxelergebnis: (h (n,), Ursache (n,), Kennzahlen, |∇σ| (n,) MPa/mm) – Werte der
    Zelle des Knotens (voxel_zellen)."""
    z = voxel_zellen(vox, st, h_max, singular, re_teil=re_teil)
    i = z["zelle"]
    return z["h"][i], z["u"][i], z["kenn"], z["J"][i]


def voxel_aus_ergebnis(erg):
    """VoxelDaten aus einem Ergebnis der Rapid-Rechnung (fem_api.Ergebnis; Knoten des Voxelnetzes im Rahmen).
    EX1/E4: mit Lastschritten zählt der Schritt mit der größten Von-Mises-Spannung (nicht der letzte: der eingerastete,
    entlastete Schnapphaken P18 hat σ ≈ 0, das Feld verfeinerte dann Rauschen bis zur FHG-Obergrenze, 88 s statt 6 s);
    Kontaktpunkte aus allen Schritten."""
    w = erg._p._w
    d0 = erg.daten
    n_ = len(d0["nodal_stress_vm"])
    # UA8: kein `or` auf Zahlenfelder (die Schritte des Programms tragen numpy-Felder → „truth value of an array“, das Rapid-
    # Ergebnis galt dann still als unbrauchbar und der Genauigkeitsregler wirkte nicht)
    schritte = d0.get("schritte")
    stufen = [x for x in (list(schritte) if schritte is not None else [])
              if isinstance(x, dict) and x.get("nodal_stress_vm") is not None and len(x["nodal_stress_vm"]) == n_]
    d = max(stufen + [d0], key=lambda x: float(np.nanmax(np.asarray(x["nodal_stress_vm"], float))))
    vm = np.asarray(d["nodal_stress_vm"], float)
    netz = getattr(w, "voxel_mesh", None)
    pkt = np.asarray(netz.points if netz is not None and netz.n_points == len(vm) else erg._vox.points, float)
    if len(pkt) != len(vm):
        raise ValueError(f"Voxelknoten ({len(pkt)}) passen nicht zum Ergebnis ({len(vm)}).")
    R = np.asarray(erg._R, float)
    S = np.stack([np.asarray(d[f"nodal_stress_{k}"], float) for k in ("xx", "yy", "zz", "xy", "yz", "xz")], axis=1)
    U = d.get("displacements")
    U = np.asarray(U, float).reshape(len(vm), 3) if U is not None else None
    kp, kh = [], []
    for x in stufen + [d0]:
        k = x.get("contact")
        if k is not None and len(k.get("pressure", [])):
            p = np.asarray(k["pressure"], float)
            zu = p > 0
            if zu.any():
                kp.append(np.vstack([np.asarray(k["slave_points"], float)[zu],
                                     np.asarray(k["master_points"], float)[zu]]) @ R)
                breite = {int(i): float(s.get("width") or 0.0) for i, s in enumerate(k.get("summary") or [])}
                dfn = np.asarray(k["definition"], np.int64)[zu]
                b = np.array([breite.get(int(i), 0.0) for i in dfn])
                kh.append(np.concatenate([b, b]))
    kp, kh = (np.vstack(kp), np.concatenate(kh)) if kp else (None, None)
    teil = d0.get("node_part")
    env = [float(np.nanpercentile(e["vm"], 99.5)) for e in (d0.get("stellungen") or [])
           if isinstance(e, dict) and e.get("vm") is not None and len(e["vm"]) == n_]
    return VoxelDaten(punkte=pkt @ R, rahmen=pkt, spannung=S, vm=vm, verschiebung=U,
                      teil=np.asarray(teil, np.int64) if teil is not None and len(teil) == len(vm) else None,
                      kontakt_punkte=kp, kontakt_h=kh, sigma_bezug=max(env) if env else None)


# ---------------------------------------------------------------------------------------------- Größenfeld
def groessenfeld(auftrag, shapes, voxel=None, steuerung=None, rueck=None):
    """Größenfeld für den Auftrag (Bauteile `shapes`, build123d) aus Geometrie und – falls gegeben – Voxelergebnis.
    Rückgabe: Groessenfeld (Ursache je Knoten, Kennzahlen und Zeiten in `info`)."""
    st = steuerung or Steuerung()
    if voxel is not None and any(k.art != "bonded" for k in auftrag.kontakte):          # NZ1: Kontaktfälle gröber
        st = replace(st, fehlerziel=st.fehlerziel * st.kontakt_fehlerfaktor,
                     kontakt_elemente=st.kontakt_elemente * st.kontakt_elemente_faktor,
                     kontakt_teiler=min(st.kontakt_teiler, st.kontakt_teiler_rapid))
    zeiten = {}
    t0 = time.perf_counter()

    def melde(text):
        if rueck is not None:
            rueck(text)

    lo, hi = huellquader(shapes)
    diag = float(np.linalg.norm(hi - lo))
    nv = auftrag.netz
    h_max = float(st.h_max or nv.h_max or diag / 20.0)
    h_min = float(st.h_min or nv.h_min or h_max / 200.0)
    pitch = None
    if voxel is not None:
        pitch = np.asarray(voxel.pitch if voxel.pitch is not None else voxelkante(voxel.rahmen), float)
        voxel.pitch = pitch
    # Gitter: so fein, wie gitter_max Knoten erlauben (dünne Wände brauchen mehrere Knoten über die Dicke), nicht feiner
    # als h_min, höchstens h_max/4
    rand = 2.0
    ausdehnung = hi - lo
    g = float(np.prod(ausdehnung) / st.gitter_max) ** (1 / 3)
    for _ in range(3):
        g = float(np.prod(ausdehnung + 2 * rand * g) / st.gitter_max) ** (1 / 3)
    g = min(max(g, h_min), h_max / 4.0)
    ursprung = lo - rand * g
    n = np.ceil((ausdehnung + 2 * rand * g) / g).astype(int) + 1
    H = np.full(tuple(n), h_max, np.float64)
    U = np.zeros(tuple(n), np.int8)
    melde("Material bestimmen")
    maske = materialmaske(shapes, ursprung, g, n)
    zeiten["maske"] = time.perf_counter() - t0
    # Singularitäten
    t0 = time.perf_counter()
    h_sing_abtast = float(pitch.max()) if pitch is not None else max(g, h_max / 8.0)
    sing = singulaere_stellen(auftrag, shapes, h_sing_abtast)
    sing_alle = np.vstack([v for v in sing.values() if len(v)]) if any(len(v) for v in sing.values()) else np.zeros((0, 3))
    zeiten["singularitaeten"] = time.perf_counter() - t0
    kenn = dict(h_max=h_max, h_min=h_min, gitter=float(g), gitter_knoten=int(np.prod(n)),
                material_knoten=int(maske.sum()), singular_punkte={k: int(len(v)) for k, v in sing.items()})
    # Voxelergebnis
    if voxel is not None:
        t0 = time.perf_counter()
        melde("Voxelergebnis auswerten")
        re_teil = {i: b.werkstoff.Re for i, b in enumerate(auftrag.bauteile) if b.werkstoff.Re}
        z = voxel_zellen(voxel, st, h_max, sing_alle, re_teil=re_teil)
        hv, uv, kv, jv, pz, kz = z["h"], z["u"], z["kenn"], z["J"], z["punkte"], z["kante"]
        kenn.update(kv)
        Hv = np.full(tuple(n), np.inf)
        Uv = np.zeros(tuple(n), np.int8)
        _streuen_min(Hv, Uv, pz, hv, uv, ursprung, g)
        # Knoten ohne Zelle in der Nähe (Gitter feiner als die Zellen, Rand): nächster Wert bis 1,5 Zellkanten
        from scipy import ndimage
        leer = ~np.isfinite(Hv)
        if leer.any() and (~leer).any():
            dist, idx = ndimage.distance_transform_edt(leer, return_indices=True)
            fuell = leer & (dist * g <= 1.5 * kz + g)
            Hv[fuell] = Hv[tuple(i[fuell] for i in idx)]
            Uv[fuell] = Uv[tuple(i[fuell] for i in idx)]
        # Biegeanzeiger je Gitterknoten: größter Spannungsgradient der Voxelknoten in der Zelle
        Gg = np.zeros(tuple(n))
        q = np.floor((pz - ursprung) / g).astype(np.int64)
        ok = np.all((q >= 0) & (q < n - 1), axis=1)
        for dd in np.ndindex(2, 2, 2):
            np.maximum.at(Gg.reshape(-1), _gitter_zu(q[ok] + np.array(dd), tuple(n)), jv[ok])
        if leer.any() and (~leer).any():
            Gg[fuell] = Gg[tuple(i[fuell] for i in idx)]
        neu = Hv < H
        H[neu], U[neu] = Hv[neu], Uv[neu]
        # 5 Kontaktzonen
        if voxel.kontakt_punkte is not None and len(voxel.kontakt_punkte):
            # NZ1: das Feld ist räumlich, beide Seiten der Kontaktpunkte liegen am selben Ort. Es trägt deshalb die Größe der
            # HAUPTSEITE (kontakt_haupt_faktor × Nebenseite); die feine Nebenseite setzt kontakt_groessen als Abstandsfeld
            # (Nebenseite = Feld / kontakt_haupt_faktor). Vorher galt die feine Größe auf beiden Seiten (P18: 5–30-faches Netz).
            hc = np.where(voxel.kontakt_h > 0, voxel.kontakt_h / st.kontakt_elemente, float(pitch.min()))                 * max(1.0, float(st.kontakt_haupt_faktor))
            # EX1/E4: kein Deckel auf die Voxelkante mehr – die Kontaktgröße folgt der Grundfeinheit (Grob 5, Mittel 10,
            # Fein 15 Elemente über die Kontaktbreite, Doku 51 § 6); mit Deckel war jede Kontaktzone voxelfein (P18 Grob:
            # 0,086 statt 0,38 mm entlang des ganzen Gleitwegs → Feld 837 000 FHG, auf die Obergrenze gedeckelt, 88 s)
            _naehe(H, U, voxel.kontakt_punkte, 2.0 * float(pitch.max()), hc, 5, ursprung, g)
        zeiten["voxel"] = time.perf_counter() - t0
    # 6 dünne Wände
    t0 = time.perf_counter()
    melde("Wanddicken bestimmen")
    T = lokale_dicke(maske, g, 0.5 * st.elemente_dicke * h_max)
    if voxel is not None:                                  # Biegung (Spannung ändert sich über die Dicke) → mehr Elemente
        biegung = Gg * np.where(np.isfinite(T), T, 0.0) >= st.biegung_schwelle * kenn["sigma_max_ohne_sing"]
        hw = T / np.where(biegung, st.elemente_dicke, st.elemente_dicke_membran)
        kenn["wand_biegung_anteil"] = float(biegung[maske & np.isfinite(T)].mean()) if (maske & np.isfinite(T)).any() else 0.0
    else:
        hw = T / st.elemente_dicke
    neu = maske & (hw < H)
    H[neu], U[neu] = hw[neu], 6
    kenn["wand_min"] = float(T[maske].min()) if maske.any() else None
    zeiten["wand"] = time.perf_counter() - t0
    # 7 konkave Radien, scharfe Innenkanten ohne Voxelergebnis
    t0 = time.perf_counter()
    radien = []
    kr = float(st.kruemmung if st.kruemmung is not None else (nv.kruemmung or 0))
    if voxel is not None:
        from scipy.spatial import cKDTree
        vbaum = cKDTree(pz)
    for s in shapes:
        for P, r, konkav in konkave_radien(s, st.elemente_kreis, max(g, h_max / 4.0), alle=True):
            belastet = True
            if voxel is not None:                      # mit Voxelergebnis: nur belastete Rundungen fein
                d, j = vbaum.query(P, distance_upper_bound=1.5 * kz + r)
                sv = z["vm"][j[np.isfinite(d)]]
                belastet = bool(len(sv)) and sv.max() >= st.bezug_anteil * kenn["sigma_max_ohne_sing"]
            # Krümmung der Fläche (der Vernetzer passt mit Feld nicht selbst an): kr je Vollkreis, unbelastet nur die
            # Form (elemente_kreis_form); als Randschicht, damit sie auch im Voranschlag zählt
            n_k = kr if belastet else min(kr, st.elemente_kreis_form)
            if n_k > 0 and 2.0 * math.pi * r / n_k < h_max:
                _naehe(H, U, P, g, 2.0 * math.pi * r / n_k, 7, ursprung, g)
            hr = 2.0 * math.pi * r / st.elemente_kreis
            if not konkav or hr >= h_max or not belastet:
                continue
            radien.append(r)
            _naehe(H, U, P, r + g, hr, 7, ursprung, g)
    kenn["konkave_radien"] = sorted(set(round(r, 6) for r in radien))
    if voxel is None and len(sing["innenkante"]):
        _naehe(H, U, sing["innenkante"], 2.0 * st.faktor_innenkante * h_max + g, st.faktor_innenkante * h_max, 11,
               ursprung, g)
    zeiten["radien"] = time.perf_counter() - t0
    # 12 Verfeinerung an gewählten Flächen (erweiterte Einstellungen, UA2): h an der Fläche, nach außen wachsend
    if st.flaechen:
        t0 = time.perf_counter()
        kenn["flaechen_vorgaben"] = flaechen_vorgaben(H, U, shapes, st.flaechen, h_max, st.wachstum, ursprung, g)
        zeiten["flaechen"] = time.perf_counter() - t0
    # Kontaktflächen ohne Vorgabe (UA2, U35): Größe je Paar und Seite aus der örtlichen Netzgröße; der Vernetzer setzt
    # sie als Abstandsfeld zur Gegenseite (Nebenseite fein, Hauptseite gröber)
    t0 = time.perf_counter()
    kenn["kontakt"] = kontakt_groessen(auftrag, shapes, H, maske, ursprung, g, st, h_max, diag, U)
    # 13 EX6: Außenrundungen an Kontaktflächen und die ihnen zugewandte Gegenseite fein – NACH kontakt_groessen, damit die
    # Kontaktgröße der übrigen Fläche nicht mitsinkt (V6/V7: Median des Felds mit Vorgabe → ganzes Netz vergröbert)
    kenn["kontakt_rundungen"] = kontakt_rundungen(auftrag, shapes, H, U, kenn["kontakt"], st, h_max, h_min, ursprung, g)
    zeiten["kontakt"] = time.perf_counter() - t0
    # Material außerhalb der Maske (Oberflächenpunkte liegen bis g/2 daneben): Wert des nächsten Materialknotens
    from scipy import ndimage
    if maske.any():
        dist, idx = ndimage.distance_transform_edt(~maske, return_indices=True)
        nah = ~maske & (dist <= 2.0)
        Hm = H[tuple(i[nah] for i in idx)]
        besser = Hm < H[nah]
        sel = tuple(a[besser] for a in np.nonzero(nah))
        H[sel] = Hm[besser]
        U[sel] = U[tuple(i[nah][besser] for i in idx)]
    # Untergrenze, Übergang, Obergrenze FHG
    t0 = time.perf_counter()
    H = np.clip(H, h_min, h_max)
    roh = H.copy()
    H = uebergang(H, g, st.wachstum)
    U[H < roh * (1 - 1e-9)] = 9
    kk = kenn.get("kontakt") or {}
    k_frei = not kk.get("von_hand")                      # Kontaktgröße von Hand bleibt von Hand
    fhg = _fhg(H, maske, g) + kontakt_fhg(kk, h_max)
    kenn["fhg_schaetzung_roh"] = fhg
    skal = 1.0
    if fhg > st.fhg_max:
        # EX3: gestuft vergröbern (KR4b: gleichmäßig und ohne Kontaktzonen im Voranschlag überschritt das Netz die Grenze
        # knapp → „Vernetzen nicht möglich“): 1. kleine Spannung, 2. übriges Feld außerhalb der Kontaktzone (je höchstens
        # VERGROEBERN_STUFE_MAX), 3. alles mit den Kontaktflächen
        melde("Obergrenze der Freiheitsgrade: Größen anheben")
        c = np.ones(H.shape)
        stufen = {}
        k_fhg = (lambda f_: kontakt_fhg(kk, h_max, f_)) if k_frei else (lambda f_: kontakt_fhg(kk, h_max))
        k0 = kontakt_fhg(kk, h_max)
        for name, wahl in (("Spannung klein", np.isin(U, VERGROEBERN_ERST)), ("Feld ohne Kontakt", ~np.isin(U, (5, 13)))):
            hx = roh * c
            f_ = skalierung_fhg(hx, maske, g, h_max, st.fhg_max, zusatz=lambda _: k0, wahl=wahl,
                                c_max=VERGROEBERN_STUFE_MAX)
            c[wahl] *= f_
            stufen[name] = round(float(f_), 4)
            if f_ < VERGROEBERN_STUFE_MAX:
                break
        else:
            hx = roh * c
            f_ = skalierung_fhg(hx, maske, g, h_max, st.fhg_max, zusatz=k_fhg)
            c *= f_
            stufen["alles mit Kontakt"] = round(float(f_), 4)
            skal = f_                                    # Faktor der Kontaktgrößen
        H2 = uebergang(np.minimum(roh * c, h_max), g, st.wachstum)
        U[H2 > H * (1 + 1e-9)] = 10
        H = H2
        # EX1/E4: die Kontaktgrößen (Abstandsfeld im Vernetzer) gelten zusätzlich zum Feld – sie wachsen erst in der
        # letzten Stufe mit (vorher immer mit dem Faktor des ganzen Felds)
        if k_frei and skal > 1.0:
            for p_ in (kk.get("paare") or {}).values():
                p_["h_neben"] = min(p_["h_neben"] * skal, h_max)
                p_["h_haupt"] = min(p_["h_haupt"] * skal, h_max)
            if kk.get("h_k") is not None:
                kk["h_k"] = min(kk["h_k"] * skal, h_max)
        fhg = _fhg(H, maske, g) + kontakt_fhg(kk, h_max)
        kenn["vergroebert"] = stufen
    kenn.update(fhg_schaetzung=fhg, skalierung_fhg=skal, fhg_kontakt=kontakt_fhg(kk, h_max))
    zeiten["uebergang"] = time.perf_counter() - t0
    kenn["zeiten"] = zeiten
    feld = Groessenfeld(ursprung=ursprung, schritt=float(g), h=H.astype(np.float32), ursache=U, maske=maske,
                        singular=sing_alle, info=kenn)
    feld.info["anteile"] = feld.anteile()
    feld.info["h_min_feld"] = float(H[maske].min()) if maske.any() else float(H.min())
    return feld


# ---------------------------------------------------------------------------------------------- Netz merken (UA2)
# Ein erzeugtes Netz (Größenfeld + Tet10-Netz) wird je Prüfsumme gemerkt (U08): Netzvorschau und Rechnen – auch
# wiederholtes Rechnen nach geänderten Lasten – vernetzen nur neu, wenn sich Geometrie, Netzeinstellungen, Kontakte,
# Schrauben oder das Voxelergebnis (bei „aus dem Rapid-Ergebnis verfeinern“) geändert haben. Lasten, Lager-Werte und
# Werkstoffe gehen nicht ein (sie ändern das Netz nicht). Gmsh vernetzt bei gleicher Eingabe gleich (Kanten/Flächen
# einkernig, Doku 33 „PR2“), das gemerkte Netz ist also dasselbe wie ein neues.
NETZ_SPEICHER_MAX = 2                     # gemerkte Netze (je Netz ≈ 30 MB bei 500 000 FHG)
_netz_speicher = {}                       # Prüfsumme → NetzVorrat (Einfügereihenfolge = Alter)


@dataclass
class NetzVorrat:
    """Gemerktes Netz: Prüfsumme, Netz (inp_schreiben.Netz), netz_info (dict des Vernetzers), Größenfeld."""
    pruefsumme: str
    netz: object
    info: dict
    feld: Groessenfeld | None = None


def _brep_bytes(shapes):
    """Geometrie als B-Rep-Text ohne Anzeigenetz (Prüfsumme; Messhalterung 2,9 MB in 0,13 s)."""
    import os
    import tempfile
    from OCP.BRep import BRep_Builder
    from OCP.BRepTools import BRepTools
    from OCP.Message import Message_ProgressRange
    from OCP.TopoDS import TopoDS_Compound
    from OCP.TopTools import TopTools_FormatVersion
    b = BRep_Builder()
    c = TopoDS_Compound()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, _shape(s))
    fd, pfad = tempfile.mkstemp(suffix=".brep")
    os.close(fd)
    try:
        BRepTools.Write_s(c, pfad, False, False, TopTools_FormatVersion.TopTools_FormatVersion_VERSION_3,
                          Message_ProgressRange())
        with open(pfad, "rb") as f:
            return f.read()
    finally:
        os.remove(pfad)


def pruefsumme_netz(auftrag, shapes, voxel=None, steuerung=None):
    """Prüfsumme aller Eingaben, die das Netz bestimmen: Geometrie (B-Rep), Programmflächen, Netzvorgaben (ohne die
    Felddatei), Steuerung des Größenfelds, Kontakte (Verbund ja/nein, Bauteile, Suchabstand), Schrauben, Voxelergebnis und der
    Programmstand von Vernetzer und Netzsteuerung (eine Codeänderung verwirft gemerkte Netze)."""
    import hashlib
    import os
    h = hashlib.sha1()
    h.update(_brep_bytes(shapes))
    nv = {k: v for k, v in asdict(auftrag.netz).items() if k != "groessenfeld"}
    flaechen = [(f.nummer, f.bauteil) for f in auftrag.flaechen]
    kontakte = [(k.art == "bonded", k.bauteil_a, k.bauteil_b, k.suchabstand, k.spalt_schliessen)    # Reibung zählt nicht
                for k in auftrag.kontakte]
    schrauben = [(s.aktiv, list(s.flaechen), s.bauteil) for s in auftrag.schrauben]
    kontakte += [(sorted(k.flaechen_a or []), sorted(k.flaechen_b or []), k.neben) for k in auftrag.kontakte]    # UA6
    teil = dict(netz=nv, flaechen=flaechen, kontakte=kontakte, schrauben=schrauben, bauteile=len(auftrag.bauteile),
                steuerung={k: v for k, v in asdict(steuerung).items() if k not in ("speicher_hinweis", "speicher_pruefen")}
                if steuerung is not None else None)
    h.update(json.dumps(teil, sort_keys=True, default=str).encode())
    if voxel is not None:
        for a in (voxel.punkte, voxel.spannung, voxel.vm, voxel.verschiebung, voxel.teil, voxel.kontakt_punkte,
                  voxel.kontakt_h):
            h.update(b"-" if a is None else np.ascontiguousarray(a).tobytes())
    hier = os.path.dirname(os.path.abspath(__file__))
    for name in ("vernetzer.py", "netzsteuerung.py"):
        with open(os.path.join(hier, name), "rb") as f:
            h.update(f.read())
    return h.hexdigest()


def netz_gemerkt(pruefsumme):
    """Gemerktes Netz zur Prüfsumme oder None."""
    return _netz_speicher.get(pruefsumme)


def netz_merken(vorrat):
    _netz_speicher.pop(vorrat.pruefsumme, None)
    _netz_speicher[vorrat.pruefsumme] = vorrat
    while len(_netz_speicher) > NETZ_SPEICHER_MAX:
        _netz_speicher.pop(next(iter(_netz_speicher)))


def netz_speicher_leeren():
    _netz_speicher.clear()


# NZ1: Speichervorprüfung. CalculiX braucht etwa RAM_JE_FHG_GB·FHG (Linear, Doku 51 § 1.6; gemessen NZ1: 119 000–158 000 FHG
# → 1,0–1,4 GB), mit Kontakt/Nichtlinearität deutlich mehr (Faktor RAM_FAKTOR_KONTAKT; die UA8-Rechnungen mit 274 000 FHG
# brachen bei 4,8 GB frei ab). Reserve und Sicherheit wie der Wächter in ccx_lauf (1 GB) und die Warnung im Voranschlag (1,3).
RAM_JE_FHG_GB = 7e-6
RAM_FAKTOR_KONTAKT = 2.5
RAM_SICHERHEIT = 1.3
RAM_RESERVE_GB = 1.0
FHG_MIN_SPEICHER = 20_000


def fhg_grenze_speicher(frei_gb, kontakt=False, reserve_gb=RAM_RESERVE_GB):
    """Größte Zahl der Freiheitsgrade, die die Rechnung bei `frei_gb` GB freiem Arbeitsspeicher noch übersteht
    (nie unter FHG_MIN_SPEICHER – dann meldet der Wächter verständlich)."""
    je = RAM_JE_FHG_GB * (RAM_FAKTOR_KONTAKT if kontakt else 1.0) * RAM_SICHERHEIT
    return max(FHG_MIN_SPEICHER, int((float(frei_gb) - reserve_gb) / je))


def _steuerung_fertig(auftrag, steuerung):
    st = steuerung_aus(steuerung) if isinstance(steuerung, dict) else (steuerung or Steuerung())
    if st.fhg_max == Steuerung.fhg_max and auftrag.netz.fhg_max:
        st.fhg_max = int(auftrag.netz.fhg_max)
    try:                                                  # NZ1: Obergrenze an den freien Arbeitsspeicher anpassen
        if not st.speicher_pruefen:
            return st
        import psutil
        frei = psutil.virtual_memory().available / 2 ** 30
        kontakt = any(k.art != "bonded" for k in auftrag.kontakte) or bool(getattr(auftrag.rechnung, "grosse_verformung", False))
        grenze = fhg_grenze_speicher(frei, kontakt)
        if grenze < st.fhg_max:
            def zahl(n):
                return f"{n:,}".replace(",", " ")
            bedarf = RAM_JE_FHG_GB * (RAM_FAKTOR_KONTAKT if kontakt else 1.0) * grenze
            st.speicher_hinweis = (f"Obergrenze von {zahl(st.fhg_max)} auf {zahl(grenze)} Freiheitsgrade gesenkt: frei sind nur "
                                   f"{frei:.1f} GB Arbeitsspeicher, die Rechnung{' mit Kontakt' if kontakt else ''} braucht "
                                   f"etwa {bedarf:.1f} GB. Mit weniger belegtem Arbeitsspeicher (andere Programme schließen) "
                                   "wird das Netz feiner.")
            st.speicher_hinweis = st.speicher_hinweis.replace(f"{frei:.1f} GB", f"{frei:.1f} GB".replace(".", ","))                 .replace(f"{bedarf:.1f} GB", f"{bedarf:.1f} GB".replace(".", ","))
            st.fhg_max = grenze
    except Exception:                                     # noqa: BLE001 – ohne psutil keine Vorprüfung, der Wächter bleibt
        pass
    return st


def vernetze_gesteuert(auftrag, shapes, voxel=None, steuerung=None, rueck=None, abbruch=None, merken=True):
    """Größenfeld und Tet10-Netz ohne Rechnung (Netzvorschau). Rückgabe NetzVorrat; mit `merken` aus dem Speicher, wenn
    die Prüfsumme passt (info["wiederverwendet"] = True), sonst neu und gemerkt. Läuft im Hintergrundfaden, der Vernetzer
    als eigener Prozess (wie rechnung.rechne). rueck(text) bzw. rueck(Fortschritt) wie rechne_gesteuert."""
    from src.praezise import ccx_lauf as C
    from src.praezise.geometrie import schreibe_brep
    from src.praezise.inp_schreiben import Netz
    st = _steuerung_fertig(auftrag, steuerung)
    t0 = time.perf_counter()
    summe = pruefsumme_netz(auftrag, shapes, voxel, st)
    alt = netz_gemerkt(summe) if merken else None
    if alt is not None:                                  # Kopie der Kennzahlen: das gemerkte Netz bleibt unverändert
        return NetzVorrat(pruefsumme=summe, netz=alt.netz, feld=alt.feld,
                          info=dict(alt.info, wiederverwendet=True, zeit_pruefsumme_s=time.perf_counter() - t0))
    t0 = time.perf_counter()
    feld = groessenfeld(auftrag, shapes, voxel=voxel, steuerung=st, rueck=rueck)
    feld.info["zeit_feld_s"] = time.perf_counter() - t0
    ao = C.Arbeitsordner(auftrag.name + "_vorschau", behalten=False)
    with ao:
        schreibe_brep(shapes, ao.datei("modell.brep"))
        feld.speichern(ao.datei("groesse.npz"))
        auftrag.netz.groessenfeld = {"datei": "groesse.npz"}
        auftrag.speichern(ao.datei("auftrag.json"))
        lauf = C.python_starten("src.praezise.vernetzer", [ao.pfad], ao.pfad, rueckmeldung=rueck)
        while lauf.laeuft:
            if abbruch is not None and abbruch():
                lauf.abbrechen()
                break
            time.sleep(0.05)
        e = lauf.warte()
        if not e.ok:
            from src.praezise.rechnung import RechnungFehler
            raise RechnungFehler(e.meldung, ao.pfad)
        netz = Netz.laden(ao.datei("netz.npz"))
        with open(ao.datei("netz_info.json"), encoding="utf-8") as f:
            info = json.load(f)
    info["groessenfeld"] = dict(info.get("groessenfeld") or {}, zeit_feld_s=feld.info.get("zeit_feld_s"),
                                anteile=feld.anteile())
    info["wiederverwendet"] = False
    if st.speicher_hinweis:
        info["speicher_hinweis"] = st.speicher_hinweis
    vorrat = NetzVorrat(pruefsumme=summe, netz=netz, info=info, feld=feld)
    if merken:
        netz_merken(vorrat)
    return vorrat


# ---------------------------------------------------------------------------------------------- Ablauf
def rechne_gesteuert(auftrag, shapes, voxel=None, steuerung=None, rueck=None, feld=None, netz=None, merken=True, **kw):
    """Exact-Rechnung mit Größenfeld: Feld aus Voxelergebnis/Geometrie (oder `feld`) → rechnung.rechne.
    Netz merken (U08): `netz` = NetzVorrat (z. B. aus der Netzvorschau, vernetze_gesteuert) oder None; passt seine
    Prüfsumme – bzw. die eines gemerkten Netzes (`merken`) – zu Geometrie und Einstellungen, rechnet rechne mit diesem
    Netz ohne neues Vernetzen (netz_info["wiederverwendet"] = True), sonst wird neu vernetzt und das Netz gemerkt.
    Mit ausdrücklichem `feld` wird nichts gemerkt. Rückgabe: (PraeziseErgebnis, [Groessenfeld])."""
    from src.praezise.rechnung import rechne
    st = _steuerung_fertig(auftrag, steuerung)
    summe = None
    if feld is None and (merken or netz is not None):
        summe = pruefsumme_netz(auftrag, shapes, voxel, st)
        vorrat = netz if isinstance(netz, NetzVorrat) and netz.pruefsumme == summe else (
            netz_gemerkt(summe) if merken else None)
        if vorrat is not None:
            if rueck is not None:
                rueck("Vorhandenes Netz wird verwendet")
            erg = rechne(auftrag, shapes, groessenfeld=vorrat.feld, netz_fertig=(vorrat.netz, dict(vorrat.info)), **kw)
            return erg, [vorrat.feld]
    if feld is None:
        t0 = time.perf_counter()
        feld = groessenfeld(auftrag, shapes, voxel=voxel, steuerung=st, rueck=rueck)
        feld.info["zeit_feld_s"] = time.perf_counter() - t0
    erg = rechne(auftrag, shapes, groessenfeld=feld, **kw)
    if summe is not None and merken:
        info = dict(erg.netz_info)
        info["groessenfeld"] = dict(info.get("groessenfeld") or {}, zeit_feld_s=feld.info.get("zeit_feld_s"),
                                    anteile=feld.anteile())
        netz_merken(NetzVorrat(pruefsumme=summe, netz=erg.netz, info=info, feld=feld))
    return erg, [feld]


# Regler „nur Spitzen genau ↔ überall genau“ (PR3b, Bedienung PR7): je Stufe Fehlerziel und Mindestbezug. Stufe 1
# rechnet nur die höchsten Spitzen genau (Fehler bezogen auf mindestens 70 % von σ_max*, spannungsarme Zonen grob),
# Stufe 5 auch schwach belastete Bereiche. Messung: Doku 33 „PR3b“.
# NZ1 (05.11.2026): Fehlerziele gegenüber PR3b um den Faktor 4 größer (Stufe 3 war 0,01, jetzt 0,04): das Kriterium gilt für
# lineare Elemente, Tet10 verträgt mehr; gemessen P3/P2/P4/P18 (Doku 33 „NZ1“): Ergebnis ändert sich gegenüber der alten
# Stufe 3 um < 1 %-Punkt, Netz 2–20-mal kleiner. Stufe 5 (0,01 / 0,3) ist die frühere Stufe 3.
STUFEN = {1: dict(fehlerziel=0.16, bezug_anteil=0.7, text="nur Spitzen genau – sehr schnell"),
          2: dict(fehlerziel=0.08, bezug_anteil=0.7, text="Spitzen genau – schnell"),
          3: dict(fehlerziel=0.04, bezug_anteil=0.7, text="ausgewogen (Standard)"),
          4: dict(fehlerziel=0.02, bezug_anteil=0.5, text="genau"),
          5: dict(fehlerziel=0.01, bezug_anteil=0.3, text="überall genau – langsam")}
STUFE_STANDARD = 3


def stufe_steuerung(stufe=STUFE_STANDARD, **weitere):
    """Steuerung für eine Reglerstufe (1–5), weitere Einstellungen als Schlüsselwörter (überschreiben die Stufe)."""
    s = int(stufe)
    if s not in STUFEN:
        raise ValueError(f"Stufe der Netzsteuerung 1–5, nicht {stufe!r}")
    werte = {k: v for k, v in STUFEN[s].items() if k != "text"}
    werte.update(weitere)
    return steuerung_aus(werte)


# Grundfeinheit Grob/Mittel/Fein (UA2, U05): bis v5.2.0 änderte sie nur h_max = Diagonale/Teiler; das Netz bestimmen
# aber die Geometrieterme (Wanddicke, Rundungen, Innenkanten), Grob gab z. B. am Schnapphaken 84 % der Elemente von
# Mittel, an der Lochplatte (1 mm Wand) 100 % (Doku 33 „UA2“). Jetzt skaliert die Feinheit auch diese Terme.
# „Mittel“ = die bisherigen Werte von Steuerung (Netze und Prüfungen unverändert).
FEINHEITEN = {
    # EX6: kontakt_rundung_teiler je Feinheit (Anwender: Grob aufgeweicht, Ziel ≈ 1 h für den Schnapphaken)
    "Grob": dict(teiler=10.0, elemente_dicke=1.0, elemente_dicke_membran=0.5, elemente_kreis=12.0, kruemmung=6.0,
                 faktor_innenkante=0.5, kontakt_elemente=2.0, kontakt_teiler=2.0, kontakt_rundung_teiler=3.0),
    "Mittel": dict(teiler=20.0, elemente_dicke=2.0, elemente_dicke_membran=1.0, elemente_kreis=24.0, kruemmung=12.0,
                   faktor_innenkante=0.25, kontakt_elemente=3.0, kontakt_teiler=3.0, kontakt_rundung_teiler=4.0),
    "Fein": dict(teiler=40.0, elemente_dicke=3.0, elemente_dicke_membran=1.5, elemente_kreis=36.0, kruemmung=18.0,
                 faktor_innenkante=0.15, kontakt_elemente=5.0, kontakt_teiler=5.0, kontakt_rundung_teiler=6.0)}
FEINHEIT_STANDARD = "Mittel"


def feinheit_werte(feinheit=FEINHEIT_STANDARD, stufe=STUFE_STANDARD, diagonale=None, **weitere):
    """Einstellungen (dict für steuerung_aus) aus Grundfeinheit und Reglerstufe wie im Fenster: h_max = Diagonale/Teiler
    (ohne Diagonale: aus der Geometrie), Geometrieterme der Feinheit, Spannungsterme der Stufe; `weitere` (erweiterte
    Einstellungen, Obergrenze) überschreiben beides. Leere Werte (None) in `weitere` zählen nicht."""
    if feinheit not in FEINHEITEN:
        raise ValueError(f"Grundfeinheit {', '.join(FEINHEITEN)}, nicht {feinheit!r}")
    w = {k: v for k, v in FEINHEITEN[feinheit].items() if k != "teiler"}
    w["stufe"] = int(stufe)
    if diagonale:
        w["h_max"] = float(diagonale) / FEINHEITEN[feinheit]["teiler"]
    w.update({k: v for k, v in weitere.items() if v is not None})
    return w


def steuerung_aus(werte):
    """Steuerung aus einem dict (Projekt/Suite), unbekannte Schlüssel → ValueError. „stufe“: Reglerstufe 1–5
    (STUFEN), die übrigen Schlüssel überschreiben sie. „feinheit“: Grob/Mittel/Fein (FEINHEITEN, ohne h_max)."""
    werte = dict(werte or {})
    if "feinheit" in werte:
        f = werte.pop("feinheit")
        g = feinheit_werte(f, werte.pop("stufe", STUFE_STANDARD))
        g.update(werte)
        werte = g
    if "stufe" in werte:
        s = werte.pop("stufe")
        return stufe_steuerung(s, **werte)
    st = Steuerung()
    for k, v in werte.items():
        if k not in asdict(st):
            raise ValueError(f"Unbekannte Einstellung der Netzsteuerung: {k}")
        setattr(st, k, v)
    return st
