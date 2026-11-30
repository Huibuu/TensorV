"""
Messwerkzeug (ab v4.2.24, Wunsch Nutzer): Abstände, Winkel, Radien und Hüllquader am CAD-Modell – ohne Oberfläche,
damit Tests exakt gegen Quader und Zylinder rechnen können. Die Oberfläche (main.py) wählt Punkte und Flächen aus,
zeichnet die Maßlinien und zeigt den Text.

Alle Eingaben und Ergebnisse stehen in den Koordinaten der Geometrie (im Programm: Rechenrahmen; Abstände und Winkel
ändern sich beim Drehen nicht). Messungen gelten für das unverformte Modell.

Messarten
* Punkt–Punkt:      Abstand und Komponenten (Δx, Δy, Δz)
* Punkt–Fläche:     Ebene → Normalabstand zur Ebene (Fußpunkt kann außerhalb der Fläche liegen), sonst kleinster Abstand
                    zur Fläche
* Fläche–Fläche:    beide eben und parallel → Normalabstand der Ebenen, sonst kleinster Abstand der beiden Flächen
* Winkel:           Fläche–Fläche (Flächenwinkel = 180° − Winkel der Außennormalen: Würfelecke 90°, Dach 120° bei
                    60° zwischen den Normalen), Kante–Kante (Winkel zwischen den Strecken von ihrem Schnittpunkt aus,
                    windschiefe: spitzer Winkel der Richtungen)
* Radius/Durchmesser: Zylinder-, Kugel-, Kegelfläche oder Kreiskante
* Hüllquader:       kleinster achsparalleler Quader im Modellsystem oder am Bauteil ausgerichtet (kleinstes Volumen
                    unter den Richtungen der größten Flächen)
"""
from dataclasses import dataclass, field

import numpy as np

from src import units as UN               # F16: Einheitensystem der Oberfläche (intern mm)

PARALLEL_TOL = 1e-6          # |n1 × n2| darunter: parallel

# Messarten des Werkzeugs: (Schlüssel, Menütext, Reihenfolge der zu wählenden Dinge)
ARTEN = [("punkt_punkt", "Abstand Punkt – Punkt", ("punkt", "punkt")),
         ("punkt_flaeche", "Abstand Punkt – Fläche", ("punkt", "flaeche")),
         ("flaeche_flaeche", "Abstand Fläche – Fläche", ("flaeche", "flaeche")),
         ("winkel_flaechen", "Winkel Fläche – Fläche", ("flaeche", "flaeche")),
         ("winkel_kanten", "Winkel Kante – Kante", ("kante", "kante")),
         ("radius", "Radius / Durchmesser (Zylinder, Kugel, Kreiskante)", ("rund",))]


def _z(x, nk=3):
    return f"{float(x):.{nk}f}".replace(".", ",")


def _zl(x):
    """Länge (intern mm) im gewählten System mit Komma: mm 3 Nachkommastellen, m 6 (gleiche Genauigkeit)."""
    f = UN.faktor("L")
    return _z(float(x) * f, 3 if f == 1.0 else 6)


def _unit(v):
    v = np.asarray(v, dtype=np.float64)
    n = float(np.linalg.norm(v))
    if not n > 0:
        raise ValueError("Richtung ohne Länge")
    return v / n


@dataclass
class Messergebnis:
    art: str                       # "punkt_punkt", "punkt_flaeche", "flaeche_flaeche", "winkel", "radius"
    wert: float                    # mm bzw. Grad
    einheit: str                   # "mm" | "°"
    linien: list = field(default_factory=list)       # Polylinien (n×3), die als Maßlinie gezeichnet werden
    marken: list = field(default_factory=list)       # Punkte, die markiert werden
    ort: np.ndarray = None         # Ort der Beschriftung
    daten: dict = field(default_factory=dict)

    def text(self, ins_modell=None):
        """Eine Zeile für Statusleiste und Beschriftung. ins_modell: Funktion Vektor → Modellsystem (für Δx, Δy, Δz)."""
        d = self.daten
        el = UN.einheit("L")
        if self.art == "punkt_punkt":
            dm = np.asarray(d["delta"], dtype=float)
            dm = ins_modell(dm) if ins_modell else dm
            return (f"Abstand {_zl(self.wert)} {el} (Δx {_zl(dm[0])}, Δy {_zl(dm[1])}, Δz {_zl(dm[2])})")
        if self.art == "punkt_flaeche":
            return f"Abstand Punkt–Fläche {_zl(self.wert)} {el} ({d['verfahren']})"
        if self.art == "flaeche_flaeche":
            return f"Abstand Fläche–Fläche {_zl(self.wert)} {el} ({d['verfahren']})"
        if self.art == "winkel":
            return f"Winkel {_z(self.wert, 2)}° ({d['verfahren']})"
        if self.art == "radius":
            return f"Radius {_zl(d['radius'])} {el}, Durchmesser {_zl(2.0 * d['radius'])} {el} ({d['verfahren']})"
        return f"{_zl(self.wert) if self.einheit == 'mm' else _z(self.wert)} {el if self.einheit == 'mm' else self.einheit}"

    def pfeile(self):
        """Pfeilspitzen der Maßlinie als (Spitze, Punkt dahinter): Abstände an beiden Enden der Strecke, Radius am Rand der
        Fläche, Winkel an beiden Enden des Bogens (ohne Bogen: an der Strecke)."""
        def enden(pl, vorn=True, hinten=True):
            pl = np.asarray(pl, dtype=np.float64)
            r = []
            if vorn and len(pl) >= 2:
                r.append((pl[0], pl[1]))
            if hinten and len(pl) >= 2:
                r.append((pl[-1], pl[-2]))
            return r
        if not self.linien:
            return []
        if self.art == "winkel":
            bogen = [pl for pl in self.linien if len(pl) > 2]
            return enden(bogen[0]) if bogen else enden(self.linien[0])
        if self.art == "radius":
            return enden(self.linien[0], vorn=False)
        return enden(self.linien[0])


# ---------------------------------------------------------------------------------------- Beschreibung der Geometrie
@dataclass
class Flaeche:
    art: str                       # "ebene" | "zylinder" | "kugel" | "kegel" | "sonst"
    punkt: np.ndarray              # Ebene: Punkt der Ebene · Zylinder/Kegel: Punkt der Achse · Kugel: Mittelpunkt
    richtung: np.ndarray = None    # Ebene: Außennormale · Zylinder/Kegel: Achsrichtung
    radius: float = None
    mitte: np.ndarray = None       # Mitte der Fläche (Flächenschwerpunkt)
    shape: object = None           # build123d-Fläche für Abstände


@dataclass
class Kante:
    art: str                       # "gerade" | "kreis" | "sonst"
    start: np.ndarray
    ende: np.ndarray
    mitte: np.ndarray
    richtung: np.ndarray = None    # Einheitsvektor Start → Ende (gerade)
    radius: float = None
    zentrum: np.ndarray = None     # Kreis: Mittelpunkt
    shape: object = None


def _vec(v):
    return np.array([v.X, v.Y, v.Z], dtype=np.float64)


def beschreibe_flaeche(face):
    """build123d-Fläche → Flaeche (Ebene mit Außennormale, Zylinder mit Achse und Radius, Kugel, Kegel)."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    t = str(face.geom_type).split(".")[-1].upper()
    mitte = _vec(face.center())
    if t == "PLANE":
        return Flaeche("ebene", mitte, _unit(_vec(face.normal_at())), None, mitte, face)
    ad = BRepAdaptor_Surface(face.wrapped)
    if t == "CYLINDER":
        cy = ad.Cylinder()
        ax = cy.Axis()
        loc, d = ax.Location(), ax.Direction()
        return Flaeche("zylinder", np.array([loc.X(), loc.Y(), loc.Z()]), _unit([d.X(), d.Y(), d.Z()]),
                       float(cy.Radius()), mitte, face)
    if t == "SPHERE":
        sp = ad.Sphere()
        c = sp.Location()
        return Flaeche("kugel", np.array([c.X(), c.Y(), c.Z()]), None, float(sp.Radius()), mitte, face)
    if t == "CONE":
        co = ad.Cone()
        ax = co.Axis()
        loc, d = ax.Location(), ax.Direction()
        r = float(np.linalg.norm(_lot_auf_achse(mitte, np.array([loc.X(), loc.Y(), loc.Z()]),
                                                _unit([d.X(), d.Y(), d.Z()]))[1] - mitte))   # Radius an der Mitte
        return Flaeche("kegel", np.array([loc.X(), loc.Y(), loc.Z()]), _unit([d.X(), d.Y(), d.Z()]), r, mitte, face)
    return Flaeche("sonst", mitte, None, None, mitte, face)


def beschreibe_kante(edge):
    """build123d-Kante → Kante (Strecke mit Richtung, Kreis mit Radius und Mittelpunkt)."""
    t = str(edge.geom_type).split(".")[-1].upper()
    s, e, m = _vec(edge.start_point()), _vec(edge.end_point()), _vec(edge.center())
    if t == "LINE":
        return Kante("gerade", s, e, 0.5 * (s + e), _unit(e - s), None, None, edge)
    if t == "CIRCLE":
        return Kante("kreis", s, e, m, None, float(edge.radius), _vec(edge.arc_center), edge)
    return Kante("sonst", s, e, m, None, None, None, edge)


def _lot_auf_achse(p, a0, ar):
    """Fußpunkt von p auf der Achse (a0, ar) → (Parameter, Punkt)."""
    t = float((np.asarray(p, dtype=np.float64) - a0) @ ar)
    return t, a0 + t * ar


def punkt_auf_flaeche(p, face):
    """Nächster Punkt der build123d-Fläche zu p (genau, nicht das Netz)."""
    from build123d import Vertex
    _, pa, _ = face.distance_to_with_closest_points(Vertex(*[float(x) for x in p]))
    return _vec(pa)


def naechster_eckpunkt(p, shapes, radius):
    """Nächste Ecke (CAD-Scheitelpunkt) der Körper innerhalb radius um p, sonst None – damit Punkte an Ecken einrasten."""
    best, bd = None, float(radius)
    for sh in shapes:
        for v in sh.vertices():
            q = np.array([v.X, v.Y, v.Z], dtype=np.float64)
            d = float(np.linalg.norm(q - p))
            if d <= bd:
                best, bd = q, d
    return best


# ------------------------------------------------------------------------------------------------------------- Fangen
FANG_NAMEN = {"ecke": "Ecke", "kantenmitte": "Kantenmitte", "kreismitte": "Kreismitte", "kante": "Kante",
              "flaeche": "Fläche"}
FANG_RADIUS_PX = 12.0        # Fangradius in Bildschirmpixeln
FANG_TIEFE = 6.0             # Tiefenband in Fangradien: was weiter vor/hinter dem gewählten Flächenpunkt liegt, ist verdeckt


@dataclass
class Fang:
    art: str                       # Schlüssel von FANG_NAMEN
    punkt: np.ndarray
    kante: object = None           # build123d-Kante (Art "kante", "kantenmitte", "kreismitte")


def welt_je_pixel(kamera, fokus, p, hoehe_px, blickwinkel_grad=30.0, parallel_skala=None):
    """Länge in Modelleinheiten, die an der Stelle p einem Bildschirmpixel entspricht (Perspektive oder Parallelprojektion)."""
    if parallel_skala is not None:
        return 2.0 * float(parallel_skala) / max(float(hoehe_px), 1.0)
    dist = float(np.linalg.norm(np.asarray(p, dtype=np.float64) - np.asarray(kamera, dtype=np.float64)))
    return 2.0 * dist * np.tan(np.radians(blickwinkel_grad) / 2.0) / max(float(hoehe_px), 1.0)


def punkt_auf_kante(p, edge):
    """Nächster Punkt der build123d-Kante zu p (genau, nicht der Streckenzug)."""
    from build123d import Vertex
    _, pa, _ = edge.distance_to_with_closest_points(Vertex(*[float(x) for x in p]))
    return _vec(pa)


class Fangpunkte:
    """Fangpunkte eines B-Rep (B1): Ecken, Kantenmitten, Kreismitten und die Kanten selbst (als Streckenzüge). `fange` sucht
    zu einem gewählten Flächenpunkt p und der Blickrichtung d den Fangpunkt im Fangradius r (Modelleinheiten, quer zur
    Blickrichtung gemessen). Vorrang: Ecke > Mittelpunkt (Kanten-/Kreismitte) > Kante; dazwischen entscheidet der Abstand im
    Bild, bei Gleichstand der Tiefenabstand. Punkte weiter als FANG_TIEFE · r vor oder hinter p gelten als verdeckt."""

    def __init__(self, shapes):
        ecken, mitten, mitten_art, mitten_kante = [], [], [], []
        sa, sb, skante = [], [], []
        self.kanten = []
        for sh in shapes:
            ecken += [[v.X, v.Y, v.Z] for v in sh.vertices()]
            for e in sh.edges():
                ki = len(self.kanten)
                self.kanten.append(e)
                t = str(e.geom_type).split(".")[-1].upper()
                if t == "LINE":
                    s, en = _vec(e.start_point()), _vec(e.end_point())
                    pts = np.vstack([s, en])
                    mitten.append(0.5 * (s + en))
                    mitten_art.append("kantenmitte")
                    mitten_kante.append(ki)
                else:
                    pts = np.array([_vec(e.position_at(u)) for u in np.linspace(0.0, 1.0, 33)])
                    if t == "CIRCLE":
                        mitten.append(_vec(e.arc_center))
                        mitten_art.append("kreismitte")
                        mitten_kante.append(ki)
                    if not e.is_closed:
                        mitten.append(_vec(e.position_at(0.5)))
                        mitten_art.append("kantenmitte")
                        mitten_kante.append(ki)
                sa.append(pts[:-1])
                sb.append(pts[1:])
                skante += [ki] * (len(pts) - 1)
        self.ecken = np.array(ecken, dtype=np.float64).reshape(-1, 3)
        self.mitten = np.array(mitten, dtype=np.float64).reshape(-1, 3)
        self.mitten_art, self.mitten_kante = mitten_art, mitten_kante
        self.sa = np.vstack(sa) if sa else np.zeros((0, 3))
        self.sb = np.vstack(sb) if sb else np.zeros((0, 3))
        self.skante = np.array(skante, dtype=np.int64)

    @staticmethod
    def _quer(X, p, d, r, tiefe):
        """Index des besten Punkts aus X (n×3) im Fangband um die Sehstrahl-Achse durch p, sonst None."""
        if len(X) == 0:
            return None
        c = X - p
        t = c @ d
        dl = np.linalg.norm(c - t[:, None] * d, axis=1)
        ok = (dl <= r) & (np.abs(t) <= tiefe)
        if not ok.any():
            return None
        return int(np.flatnonzero(ok)[np.argmin((dl + 0.2 * np.abs(t))[ok])])

    def fange_kante(self, p, d, r, tiefe=None):
        """Nächste Kante im Fangband → (Punkt auf der Kante (genau), build123d-Kante) oder None."""
        p, d = np.asarray(p, dtype=np.float64), _unit(d)
        tiefe = FANG_TIEFE * r if tiefe is None else tiefe
        if len(self.sa) == 0:
            return None
        ca, cb = self.sa - p, self.sb - p
        ta, tb = ca @ d, cb @ d
        la, lb = ca - ta[:, None] * d, cb - tb[:, None] * d
        sg = lb - la
        n2 = (sg * sg).sum(axis=1)
        s = np.where(n2 > 0, np.clip(-(la * sg).sum(axis=1) / np.where(n2 > 0, n2, 1.0), 0.0, 1.0), 0.0)
        dl = np.linalg.norm(la + s[:, None] * sg, axis=1)
        t = ta + s * (tb - ta)
        ok = (dl <= r) & (np.abs(t) <= tiefe)
        if not ok.any():
            return None
        i = int(np.flatnonzero(ok)[np.argmin((dl + 0.2 * np.abs(t))[ok])])
        kante = self.kanten[int(self.skante[i])]
        return punkt_auf_kante(self.sa[i] + s[i] * (self.sb[i] - self.sa[i]), kante), kante

    def fange(self, p, d, r, tiefe=None):
        """Fangpunkt zu p (Flächenpunkt unter dem Zeiger) → Fang oder None (dann gilt der Flächenpunkt)."""
        p, d = np.asarray(p, dtype=np.float64), _unit(d)
        tiefe = FANG_TIEFE * r if tiefe is None else tiefe
        i = self._quer(self.ecken, p, d, r, tiefe)
        if i is not None:
            return Fang("ecke", self.ecken[i].copy())
        i = self._quer(self.mitten, p, d, r, tiefe)
        if i is not None:
            return Fang(self.mitten_art[i], self.mitten[i].copy(), self.kanten[self.mitten_kante[i]])
        k = self.fange_kante(p, d, r, tiefe)
        if k is not None:
            return Fang("kante", k[0], k[1])
        return None


# --------------------------------------------------------------------------------------------------------- Abstände
def abstand_punkt_punkt(p, q):
    p, q = np.asarray(p, dtype=np.float64), np.asarray(q, dtype=np.float64)
    d = q - p
    return Messergebnis("punkt_punkt", float(np.linalg.norm(d)), "mm", [np.vstack([p, q])], [p, q], 0.5 * (p + q),
                        {"delta": d, "verfahren": "Punkt–Punkt"})


def abstand_punkt_flaeche(p, fl):
    """Ebene: Normalabstand zur (unendlichen) Ebene, Fußpunkt als Ende der Maßlinie; sonst kleinster Abstand zur Fläche."""
    p = np.asarray(p, dtype=np.float64)
    if fl.art == "ebene":
        dn = float((p - fl.punkt) @ fl.richtung)
        fuss = p - dn * fl.richtung
        verf = "Normalabstand zur Ebene"
        # liegt der Fußpunkt neben der Fläche, sagt der Text es dazu
        try:
            if np.linalg.norm(punkt_auf_flaeche(fuss, fl.shape) - fuss) > 1e-6 * max(1.0, abs(dn)):
                verf += ", Fußpunkt außerhalb der Fläche"
        except Exception:                      # noqa: BLE001 – ohne build123d-Fläche (Test) keine Aussage
            pass
        wert = abs(dn)
    else:
        if fl.shape is None:
            raise ValueError("Fläche ohne Geometrie")
        fuss = punkt_auf_flaeche(p, fl.shape)
        wert = float(np.linalg.norm(fuss - p))
        verf = "kleinster Abstand zur Fläche"
    return Messergebnis("punkt_flaeche", wert, "mm", [np.vstack([p, fuss])], [p, fuss], 0.5 * (p + fuss),
                        {"fusspunkt": fuss, "verfahren": verf})


def abstand_flaeche_flaeche(f1, f2):
    """Zwei ebene parallele Flächen: Normalabstand der Ebenen (Maßlinie senkrecht, von der Mitte der Fläche 1 aus),
    sonst kleinster Abstand der beiden Flächen (Berühren/Durchdringen: 0)."""
    if f1.art == "ebene" and f2.art == "ebene" and np.linalg.norm(np.cross(f1.richtung, f2.richtung)) < PARALLEL_TOL:
        a = f1.mitte
        dn = float((a - f2.punkt) @ f2.richtung)
        b = a - dn * f2.richtung
        return Messergebnis("flaeche_flaeche", abs(dn), "mm", [np.vstack([a, b])], [a, b], 0.5 * (a + b),
                            {"verfahren": "parallel, Normalabstand"})
    if f1.shape is None or f2.shape is None:
        raise ValueError("Fläche ohne Geometrie")
    d, pa, pb = f1.shape.distance_to_with_closest_points(f2.shape)
    pa, pb = _vec(pa), _vec(pb)
    return Messergebnis("flaeche_flaeche", float(d), "mm", [np.vstack([pa, pb])], [pa, pb], 0.5 * (pa + pb),
                        {"verfahren": "kleinster Abstand"})


# ---------------------------------------------------------------------------------------------------------- Winkel
def _bogen(zentrum, u, v, winkel_deg, r, n=24):
    """Kreisbogen um zentrum von Richtung u über winkel_deg in Richtung v (u, v Einheitsvektoren, nicht parallel)."""
    w = v - (v @ u) * u
    w = _unit(w)
    ph = np.radians(np.linspace(0.0, winkel_deg, n))
    return zentrum[None, :] + r * (np.cos(ph)[:, None] * u[None, :] + np.sin(ph)[:, None] * w[None, :])


def winkel_flaechen(f1, f2, laenge=None):
    """Flächenwinkel zweier Ebenen = 180° − Winkel der Außennormalen. Ebene und Zylinder (Achse) bzw. zwei Zylinder:
    spitzer Winkel der Richtungen. laenge: Größe der Zeichnung (Bogenradius)."""
    arten = {f1.art, f2.art}
    if f1.art == "ebene" and f2.art == "ebene":
        n1, n2 = f1.richtung, f2.richtung
        theta = float(np.degrees(np.arccos(np.clip(n1 @ n2, -1.0, 1.0))))      # Winkel der Außennormalen
        wert = 180.0 - theta
        # Ort: engste Stelle der beiden Flächen (gemeinsame Kante), sonst Mitte zwischen den Flächenmitten
        if f1.shape is not None and f2.shape is not None:
            _, pa, pb = f1.shape.distance_to_with_closest_points(f2.shape)
            ort = 0.5 * (_vec(pa) + _vec(pb))
        else:
            ort = 0.5 * (f1.mitte + f2.mitte)
        verf = f"Flächenwinkel, Normalen {_z(theta, 2)}° zueinander"
        lin = []
        t = np.cross(n1, n2)
        if np.linalg.norm(t) > PARALLEL_TOL:
            t = _unit(t)
            v1 = (f1.mitte - ort) - ((f1.mitte - ort) @ t) * t
            v2 = (f2.mitte - ort) - ((f2.mitte - ort) @ t) * t
            if np.linalg.norm(v1) > 0 and np.linalg.norm(v2) > 0:
                v1, v2 = _unit(v1), _unit(v2)
                L = laenge or 0.2 * max(np.linalg.norm(f1.mitte - ort), np.linalg.norm(f2.mitte - ort), 1.0)
                lin = [np.vstack([ort, ort + L * v1]), np.vstack([ort, ort + L * v2]),
                       _bogen(ort, v1, v2, wert, 0.6 * L)]
        return Messergebnis("winkel", wert, "°", lin, [ort], ort,
                            {"verfahren": verf, "normalenwinkel": theta})
    if arten <= {"ebene", "zylinder", "kegel"} and ({"zylinder", "kegel"} & arten):
        d1, d2 = f1.richtung, f2.richtung
        if f1.art == "ebene" or f2.art == "ebene":                              # Achse gegen Ebene
            ebene, rund = (f1, f2) if f1.art == "ebene" else (f2, f1)
            wert = float(np.degrees(np.arcsin(np.clip(abs(ebene.richtung @ rund.richtung), 0.0, 1.0))))
            verf = "Achse gegen Ebene"
        else:
            wert = float(np.degrees(np.arccos(np.clip(abs(d1 @ d2), 0.0, 1.0))))
            verf = "Achse gegen Achse"
        ort = 0.5 * (f1.mitte + f2.mitte)
        return Messergebnis("winkel", wert, "°", [], [ort], ort, {"verfahren": verf})
    raise ValueError("Winkel nur zwischen Ebenen, Zylindern und Kegeln (Achse)")


def winkel_kanten(k1, k2):
    """Winkel zwischen zwei Strecken. Schneiden sie sich (oder berühren sich an einem Ende): Winkel zwischen den
    Strecken vom Schnittpunkt aus (Dreieckswinkel, Würfelecke 90°). Windschief/parallel: spitzer Winkel der Richtungen."""
    if k1.art != "gerade" or k2.art != "gerade":
        raise ValueError("Winkel zwischen Kanten nur für gerade Kanten")
    d1, d2 = k1.richtung, k2.richtung
    c = float(np.clip(d1 @ d2, -1.0, 1.0))
    spitz = float(np.degrees(np.arccos(abs(c))))
    n = np.cross(d1, d2)
    nn = float(np.linalg.norm(n))
    if nn < PARALLEL_TOL:
        a = k1.mitte
        b = a - ((a - k2.start) - ((a - k2.start) @ d2) * d2)
        return Messergebnis("winkel", 0.0, "°", [np.vstack([a, b])], [a, b], 0.5 * (a + b),
                            {"verfahren": "parallele Kanten"})
    # kürzeste Verbindung der beiden Geraden: s1 + t d1 und s2 + u d2
    w0 = k1.start - k2.start
    A = np.array([[d1 @ d1, -(d1 @ d2)], [-(d1 @ d2), d2 @ d2]])
    rhs = -np.array([w0 @ d1, -(w0 @ d2)])
    t, u = np.linalg.solve(A, rhs)
    p1, p2 = k1.start + t * d1, k2.start + u * d2
    ort = 0.5 * (p1 + p2)
    if np.linalg.norm(p1 - p2) < 1e-7 * max(1.0, np.linalg.norm(p1)):                # Schnittpunkt
        v1 = k1.ende - ort if np.linalg.norm(k1.ende - ort) >= np.linalg.norm(k1.start - ort) else k1.start - ort
        v2 = k2.ende - ort if np.linalg.norm(k2.ende - ort) >= np.linalg.norm(k2.start - ort) else k2.start - ort
        u1, u2 = _unit(v1), _unit(v2)
        wert = float(np.degrees(np.arccos(np.clip(u1 @ u2, -1.0, 1.0))))
        L = 0.4 * min(np.linalg.norm(v1), np.linalg.norm(v2))
        lin = [np.vstack([ort, ort + L * u1]), np.vstack([ort, ort + L * u2])]
        if 0.0 < wert < 180.0:
            lin.append(_bogen(ort, u1, u2, wert, 0.6 * L))
        return Messergebnis("winkel", wert, "°", lin, [ort], ort, {"verfahren": "Kanten mit gemeinsamem Punkt"})
    return Messergebnis("winkel", spitz, "°", [np.vstack([p1, p2])], [p1, p2], ort,
                        {"verfahren": "windschiefe Kanten, spitzer Winkel der Richtungen"})


# ------------------------------------------------------------------------------------------------- Radius/Durchmesser
def radius_durchmesser(obj, p=None):
    """Radius einer Zylinder-/Kugel-/Kegelfläche (Flaeche) oder Kreiskante (Kante). p: gewählter Punkt – die Maßlinie
    läuft vom Mittelpunkt/der Achse zur Fläche an dieser Stelle (sonst zur Flächenmitte)."""
    if isinstance(obj, Kante):
        if obj.art != "kreis":
            raise ValueError("Keine Kreiskante")
        z = obj.zentrum
        q = obj.mitte if p is None else None
        if p is not None:
            v = np.asarray(p, dtype=np.float64) - z
            # in die Kreisebene: Ebenennormale aus Start, Ende, Mitte der Kante nicht sicher → über den Punkt auf dem Kreis
            q = z + _unit(v) * obj.radius if np.linalg.norm(v) > 0 else obj.start
        else:
            q = obj.start
        return Messergebnis("radius", obj.radius, "mm", [np.vstack([z, q])], [z, q], 0.5 * (z + q),
                            {"radius": obj.radius, "verfahren": "Kreiskante"})
    if obj.art not in ("zylinder", "kugel", "kegel"):
        raise ValueError("Radius nur für Zylinder-, Kugel- und Kegelflächen")
    pick = obj.mitte if p is None else np.asarray(p, dtype=np.float64)
    if obj.art == "kugel":
        z = obj.punkt
        r = obj.radius
        q = z + _unit(pick - z) * r
    else:
        _, z = _lot_auf_achse(pick, obj.punkt, obj.richtung)
        v = pick - z
        r = float(np.linalg.norm(v))                       # Kegel: Radius an der gewählten Stelle
        if obj.art == "zylinder":
            r = obj.radius
        q = z + _unit(v) * r if np.linalg.norm(v) > 0 else z
    return Messergebnis("radius", float(r), "mm", [np.vstack([z, q])], [z, q], 0.5 * (z + q),
                        {"radius": float(r), "verfahren": {"zylinder": "Zylinderfläche", "kugel": "Kugelfläche",
                                                           "kegel": "Kegelfläche an der gewählten Stelle"}[obj.art]})


# ---------------------------------------------------------------------------------------------------------- Hüllquader
def _bbox_in_achsen(shapes, Q):
    """Genauer Hüllquader in einem gedrehten Achsensystem (Zeilen von Q = Achsen) → (min, max) in diesen Achsen."""
    from src.geometry import grid_frame as GF
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for sh in shapes:
        bb = GF.drehe_shape(sh, Q).bounding_box()
        lo = np.minimum(lo, [bb.min.X, bb.min.Y, bb.min.Z])
        hi = np.maximum(hi, [bb.max.X, bb.max.Y, bb.max.Z])
    return lo, hi


def _rechtssystem(Q):
    Q = np.asarray(Q, dtype=np.float64).copy()
    if np.linalg.det(Q) < 0:
        Q[2] = -Q[2]
    return Q


def huellquader(shapes, achsen=None, ausgerichtet=False):
    """Hüllquader der Körper (build123d). achsen: 3×3, Zeilen = Richtungen der Quaderachsen in den Koordinaten der
    Körper (Standard: Koordinatenachsen; im Programm: die Achsen des Modellsystems). ausgerichtet: zusätzlich die
    Richtungen der größten ebenen/zylindrischen Flächen prüfen und den Quader mit dem kleinsten Volumen nehmen.

    Rückgabe: größe (3, Länge längs achsen[i]), mitte (3, Körperkoordinaten), achsen (3×3), ecken (8×3, Körper-
    koordinaten), volumen."""
    Q0 = _rechtssystem(np.eye(3) if achsen is None else achsen)
    kandidaten = [Q0]
    if ausgerichtet:
        from src.geometry import grid_frame as GF
        dirs, _ = GF.richtungen(shapes)
        cl = GF.buendeln(dirs)[:5]
        for i, (di, _) in enumerate(cl):
            for dj, _ in cl[i + 1:]:
                if abs(float(di @ dj)) < 1e-3:                                    # rechtwinklige Paare
                    e1 = di / np.linalg.norm(di)
                    e2 = dj - (dj @ e1) * e1
                    e2 /= np.linalg.norm(e2)
                    kandidaten.append(_rechtssystem(np.vstack([e1, e2, np.cross(e1, e2)])))
    best = None
    for Q in kandidaten:
        lo, hi = _bbox_in_achsen(shapes, Q)
        vol = float(np.prod(hi - lo))
        if best is None or vol < best[0] * (1.0 - 1e-9):
            best = (vol, Q, lo, hi)
    vol, Q, lo, hi = best
    if ausgerichtet:                                        # Länge ≥ Breite ≥ Höhe
        order = np.argsort(-(hi - lo), kind="stable")
        Q, lo, hi = Q[order], lo[order], hi[order]
        if np.linalg.det(Q) < 0:
            Q[2] = -Q[2]
            lo[2], hi[2] = -hi[2], -lo[2]
    groesse = hi - lo
    mitte_q = 0.5 * (lo + hi)
    ecken_q = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    return {"groesse": groesse, "mitte": mitte_q @ Q, "achsen": Q, "ecken": ecken_q @ Q, "volumen": vol}
