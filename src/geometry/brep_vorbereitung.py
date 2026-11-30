"""
Vorbereitete Flächen für den B-Rep des STL-Imports (Z11b).

Was OpenCASCADE sonst in ShapeFix_Face selbst herausfindet – Parameterkurven der Randkanten (Projektion auf die Fläche),
Lage der Naht periodischer Flächen, Umlaufsinn, Kantentoleranzen –, wird hier mit numpy für ein ganzes Gebiet auf
einmal berechnet; OpenCASCADE setzt die fertigen Teile mit BRep_Builder nur noch zusammen.

Grundlage: geschlossene Formeln für Abbildung und Rückprojektion der Elementarflächen (Ebene, Zylinder, Kegel, Kugel,
Torus) im Achssystem (gp_Ax3) der Trägerfläche, so wie OpenCASCADE sie parametrisiert. Die Randpunkte eines Gebiets
werden in (u, v) abgebildet und in periodischen Richtungen an der größten Lücke der Werte aufgeschnitten – die
Parameterkurven laufen dann stetig über die Naht der Trägerfläche hinweg (Werte außerhalb von [0, 2π) sind auf
periodischen Flächen zulässig). Gebiete, die einmal ganz herumlaufen (keine Lücke: Ring, voller Zylinder), bekommen
eine Nahtkante mit zwei Parameterkurven (C und C + 2π).

Parameterkurve je Kante: B-Spline Grad 1 in (u, v) mit den Knoten der 3D-Kurve (Bogenlänge bzw. Winkel an den
Netzpunkten), Intervalle mit Abweichung > tol werden halbiert. Kantentoleranz = gemessene Abweichung zwischen
3D-Kurve und Fläche(Parameterkurve). Umlaufsinn und Flächeninhalt aus dem Randintegral A = ∮ J(v)·u dv (das
Flächenelement J hängt bei allen fünf Typen nur von v ab).
"""
import numpy as np

_ZWEI_PI = 2.0 * np.pi
_FRAK = np.array([0.25, 0.5, 0.75])


class Abbildung:
    """(u, v) ↔ Punkt für eine OCCT-Elementarfläche (typ = PLANE, CYLINDER, CONE, SPHERE, TORUS)."""

    def __init__(self, surf, typ):
        ax = surf.Position()
        self.o = np.array([ax.Location().X(), ax.Location().Y(), ax.Location().Z()])
        self.ex = np.array([ax.XDirection().X(), ax.XDirection().Y(), ax.XDirection().Z()])
        self.ey = np.array([ax.YDirection().X(), ax.YDirection().Y(), ax.YDirection().Z()])
        self.ez = np.array([ax.Direction().X(), ax.Direction().Y(), ax.Direction().Z()])
        self.typ = typ
        self.per_u = typ != "PLANE"
        self.per_v = typ == "TORUS"
        self.skala = (1.0, 1.0)                    # mm je Parametereinheit in u und v (ungefähr; Knotenzahl der Ausgleichsfläche)
        if typ == "CYLINDER":
            self.r = surf.Radius()
            self.skala = (self.r, 1.0)
        elif typ == "CONE":
            self.a, self.R = surf.SemiAngle(), surf.RefRadius()
            self.sa, self.ca = np.sin(self.a), np.cos(self.a)
            self.skala = (max(self.R, 1e-9), 1.0)
        elif typ == "SPHERE":
            self.r = surf.Radius()
            self.skala = (self.r, self.r)
        elif typ == "TORUS":
            self.R, self.r = surf.MajorRadius(), surf.MinorRadius()
            self.skala = (self.R + self.r, self.r)

    def _lokal(self, X):
        q = np.asarray(X, float) - self.o
        return q @ self.ex, q @ self.ey, q @ self.ez

    def uv(self, X):
        """Nächster Flächenpunkt in Parametern (u im Grundbereich (−π, π])."""
        x, y, z = self._lokal(X)
        if self.typ == "PLANE":
            return x, y
        u = np.arctan2(y, x)
        rho = np.hypot(x, y)
        if self.typ == "CYLINDER":
            v = z
        elif self.typ == "CONE":
            v = (rho - self.R) * self.sa + z * self.ca
        elif self.typ == "SPHERE":
            v = np.arctan2(z, rho)
        else:
            v = np.arctan2(z, rho - self.R)
        return u, v

    def achsnah(self, X, tol):
        """Punkte, an denen u nicht bestimmt ist (Pol der Kugel, Spitze des Kegels, Achse)."""
        x, y, z = self._lokal(X)
        rho = np.hypot(x, y)
        if self.typ == "PLANE":
            return np.zeros(len(rho), dtype=bool)
        if self.typ == "TORUS":
            return np.hypot(rho - self.R, z) < tol
        return rho < 10 * tol

    def punkt(self, u, v):
        u, v = np.asarray(u, float), np.asarray(v, float)
        if self.typ == "PLANE":
            return self.o + u[:, None] * self.ex + v[:, None] * self.ey
        cu, su = np.cos(u)[:, None], np.sin(u)[:, None]
        if self.typ == "CYLINDER":
            rad, h = np.full(len(u), self.r), v
        elif self.typ == "CONE":
            rad, h = self.R + v * self.sa, v * self.ca
        elif self.typ == "SPHERE":
            rad, h = self.r * np.cos(v), self.r * np.sin(v)
        else:
            rad, h = self.R + self.r * np.cos(v), self.r * np.sin(v)
        return self.o + rad[:, None] * (cu * self.ex + su * self.ey) + h[:, None] * self.ez

    def jacobi(self, v):
        """Flächenelement |S_u × S_v| (nur von v abhängig)."""
        v = np.asarray(v, float)
        if self.typ == "PLANE":
            return np.ones_like(v)
        if self.typ == "CYLINDER":
            return np.full_like(v, self.r)
        if self.typ == "CONE":
            return self.R + v * self.sa
        if self.typ == "SPHERE":
            return self.r * self.r * np.cos(v)
        return self.r * (self.R + self.r * np.cos(v))


def schnitt(werte, min_luecke, kanten=None):
    """Schnittstelle einer periodischen Größe: Mitte der größten Lücke zwischen den Werten, über die keine Kante des
    Gebiets läuft (kanten = (Werte Anfang, Werte Ende) je Netzkante, kürzerer Bogen). None, wenn es keine solche Lücke
    ≥ min_luecke gibt – das Gebiet läuft ganz herum. Ohne die Kantenprüfung hielt ein grob vernetzter voller Zylinder
    (0,5 rad je Segment) die Lücke zwischen zwei Eckenspalten für frei (Z11b)."""
    w = np.sort(np.mod(werte, _ZWEI_PI))
    luecken = np.diff(np.r_[w, w[0] + _ZWEI_PI])
    for i in np.argsort(-luecken)[:8]:
        if luecken[i] < min_luecke:
            return None
        sk = w[i] + 0.5 * luecken[i]
        if kanten is None:
            return sk
        wa, wb = kanten
        d = np.mod(wb - wa + np.pi, _ZWEI_PI) - np.pi                 # kürzerer Bogen von wa nach wb
        q = np.mod(sk - wa + np.pi, _ZWEI_PI) - np.pi
        if not np.any((q * d > 0) & (np.abs(q) < np.abs(d))):
            return sk
    return None


def abwickeln(werte, s):
    """Periodische Werte in [s, s + 2π) (s = Schnittstelle)."""
    return s + np.mod(np.asarray(werte, float) - s, _ZWEI_PI)


def kurve_punkte(kurve, t):
    """3D-Punkte einer Randkante an den Parametern t (kurve aus _Baukasten: linie/kreis/polygon)."""
    art = kurve[0]
    if art == "linie":
        _, p0, e, _ = kurve
        return p0 + t[:, None] * e
    if art == "kreis":
        _, m, x, y, r, _, _ = kurve
        return m + r * (np.cos(t)[:, None] * x + np.sin(t)[:, None] * y)
    _, pts, s = kurve
    i = np.clip(np.searchsorted(s, t, side="right") - 1, 0, len(s) - 2)
    a = ((t - s[i]) / np.maximum(s[i + 1] - s[i], 1e-300))[:, None]
    return (1 - a) * pts[i] + a * pts[i + 1]


def kurve_ecken(kurve):
    """Anfangs- und Endecke (Netzpunkte) einer Randkante."""
    if kurve[0] == "linie":
        _, p0, e, t = kurve
        return np.array([p0, p0 + t[-1] * e])
    if kurve[0] == "kreis":
        return kurve[5]
    return kurve[1][[0, -1]]


def _nah(werte, ref):
    """Periodische Werte um Vielfache von 2π verschoben, so dass sie möglichst nahe bei ref liegen."""
    return ref + np.mod(np.asarray(werte, float) - ref + np.pi, _ZWEI_PI) - np.pi


def parameterkurve(abb, kurve, schnitte, tol, max_teilung=4):
    """Knoten t und (u, v) einer Parameterkurve Grad 1 für eine Kante auf der Fläche `abb`, dazu die größte Abweichung
    3D-Kurve ↔ Fläche(Parameterkurve). schnitte = (su, sv): Zahl = Schnittstelle der Gebietsabwicklung, None = nicht
    periodisch, "stetig" = stetig entlang der Kante abwickeln (Gebiet läuft ganz herum; die Lage um Vielfache von 2π
    legt der Aufrufer fest). Intervalle mit Abweichung > tol werden halbiert (feiner als tol brachte nichts, Z11b)."""
    t = np.asarray(kurve[-1], float)
    if abb.typ == "BSPLINE" and len(t) >= 2:
        # Ausgleichsfläche: Kantenstücke vorab höchstens eine Knotenweite der Fläche lang – sonst prüfen die drei
        # Stellen je Stück eine lange Kante nur grob (B-STL-2b: 64 mm lange Gerade mit zwei Polen, Abweichung bis 57 tol
        # kurz vor den Enden, Fläche ungültig)
        L = np.linalg.norm(np.diff(kurve_punkte(kurve, t), axis=0), axis=1)
        k = np.clip(np.ceil(L / max(abb.schritt, 1e-300)).astype(int), 1, 64)
        if k.max() > 1:
            t = np.concatenate([t[i] + (t[i + 1] - t[i]) * np.arange(k[i]) / k[i] for i in range(len(t) - 1)] + [t[-1:]])

    def abw(werte, k, ref=None):
        sk = schnitte[k]
        if sk is None:
            return werte
        if isinstance(sk, str):
            return np.unwrap(werte) if ref is None else _nah(werte, ref)
        return abwickeln(werte, sk)

    u, v = abb.uv(kurve_punkte(kurve, t))
    u, v = abw(u, 0), abw(v, 1)
    # Enden auf die Abbildung der Ecken legen: die Parameterkurven benachbarter Kanten treffen sich dann genau (ein Kreis
    # endet nur bis auf tol in der Ecke)
    ue, ve = abb.uv(kurve_ecken(kurve))
    u[[0, -1]] = abw(ue, 0, u[[0, -1]])
    v[[0, -1]] = abw(ve, 1, v[[0, -1]])
    for schritt in range(max_teilung + 1):
        tm = (t[:-1, None] + np.diff(t)[:, None] * _FRAK[None, :]).ravel()
        um = (u[:-1, None] + np.diff(u)[:, None] * _FRAK[None, :]).ravel()
        vm = (v[:-1, None] + np.diff(v)[:, None] * _FRAK[None, :]).ravel()
        d = np.linalg.norm(kurve_punkte(kurve, tm) - abb.punkt(um, vm), axis=1).reshape(-1, 3).max(axis=1)
        zu_gross = d > tol
        if not zu_gross.any() or schritt == max_teilung:
            break
        tn = 0.5 * (t[:-1] + t[1:])[zu_gross]
        un, vn = abb.uv(kurve_punkte(kurve, tn))
        un = abw(un, 0, 0.5 * (u[:-1] + u[1:])[zu_gross])
        vn = abw(vn, 1, 0.5 * (v[:-1] + v[1:])[zu_gross])
        t = np.r_[t, tn]
        o = np.argsort(t, kind="stable")
        t, u, v = t[o], np.r_[u, un][o], np.r_[v, vn][o]
    ende = float(np.linalg.norm(kurve_punkte(kurve, t[[0, -1]]) - abb.punkt(u[[0, -1]], v[[0, -1]]), axis=1).max())
    d_max = float(max(d.max(), ende))
    if len(t) > 2 and kurve[0] != "polygon" and abb.typ != "BSPLINE":
        # exakte 3D-Kurve (Linie, Kreis), deren Parameterkurve in (u, v) exakt eine Gerade ist (Isolinie: Kreis um die
        # Achse, Mantellinie): zwei Pole. Die Flächen-/Volumenintegration von OCCT (BRepGProp ohne Eps) verschätzt sich
        # bei Grad 1 mit vielen Knoten (Block mit Bohrung: Volumen 5e-5 daneben, Z11b). Nicht bei Polygonzügen: deren
        # Knoten liegen auf einem Netzkreis zwar gleichabständig, die Kante sind aber Sehnen. Nicht auf Ausgleichsflächen:
        # über der Ebene ist das Bild einer Geraden zwar exakt gerade, die Fläche darüber aber nicht (B-STL-2b: Kante
        # bis 57 tol neben der Fläche, Fläche ungültig).
        a = (t - t[0]) / (t[-1] - t[0])
        if (np.abs(u - (u[0] + a * (u[-1] - u[0]))).max() <= 1e-9 * (1.0 + np.abs(u).max()) and
                np.abs(v - (v[0] + a * (v[-1] - v[0]))).max() <= 1e-9 * (1.0 + np.abs(v).max())):
            return t[[0, -1]], u[[0, -1]], v[[0, -1]], d_max, ende
    return t, u, v, d_max, ende


def randintegral(u, v, jac):
    """Vorzeichenbehafteter Flächeninhalt eines geschlossenen Polygons in (u, v) mit Flächenelement jac(v):
    ∮ J(v)·u dv (Trapezregel)."""
    ju = jac(v) * u
    return float(0.5 * ((ju[:-1] + ju[1:]) * np.diff(v)).sum())


def geom2d_kurve(t, u, v):
    from OCP.Geom2d import Geom2d_BSplineCurve
    from OCP.gp import gp_Pnt2d
    from OCP.collections import Array1_gp_Pnt2d, Array1_double, Array1_int
    n = len(t)
    pol = Array1_gp_Pnt2d(1, n)
    kn = Array1_double(1, n)
    mu = Array1_int(1, n)
    for i in range(n):
        pol.SetValue(i + 1, gp_Pnt2d(float(u[i]), float(v[i])))
        kn.SetValue(i + 1, float(t[i]))
        mu.SetValue(i + 1, 2 if i in (0, n - 1) else 1)
    return Geom2d_BSplineCurve(pol, kn, mu, 1)


def _abweichung(a, soll_a, band):
    """Relative Abweichung des Flächeninhalts nach Abzug des Toleranzbands um den Rand."""
    return max(0.0, abs(a - soll_a) - band) / max(soll_a, 1e-300)


def _gleich(a, b):
    return abs(a - b) <= 1e-6 * max(1.0, abs(b)) + 1e-9


def _schleife_uv(schl, pk, wickel, fang=None):
    """Parameterkurven einer Schleife aneinanderhängen; in der Richtung `wickel` (0/1 oder None) wird jede Kante um
    Vielfache von 2π an das Ende der vorigen geschoben. Rückgabe ([(t, u, v) je Eintrag, in Kantenrichtung], u, v der
    ganzen Schleife in Schleifenrichtung) oder None, wenn sie in (u, v) nicht zusammenhängt.
    fang = (Abbildung, tol) (B-STL-2b, Ausgleichsflächen): liegen zwei Enden in (u, v) auseinander, ihre Bildpunkte im
    Raum aber ≤ tol, wird das Ende der Kante auf das der vorigen gezogen (die Kurvenenden treffen die gemeinsame Ecke nur
    bis auf ~1e-4 mm; SSBAP: Lücken bis 5e-4 mm, Draht „nicht geschlossen“)."""
    def nah(u0, v0, u1, v1):
        if fang is None:
            return False
        P = fang[0].punkt(np.array([u0, u1], float), np.array([v0, v1], float))
        return float(np.linalg.norm(P[0] - P[1])) <= fang[1]
    stuecke, uu, vv = [], [], []
    for a, b, e, vor, i in schl:
        t, u, v = pk[i][:3]
        u, v = u.copy(), v.copy()
        if uu and wickel is not None:
            w = (u, v)[wickel]
            ziel = (uu, vv)[wickel][-1][-1]
            anfang = w[0] if vor else w[-1]
            w += np.round((ziel - anfang) / _ZWEI_PI) * _ZWEI_PI
        stuecke.append((t, u, v))
        if not vor:
            u, v = u[::-1], v[::-1]
        if uu and not (_gleich(uu[-1][-1], u[0]) and _gleich(vv[-1][-1], v[0])):
            if not nah(uu[-1][-1], vv[-1][-1], u[0], v[0]):
                return None
            u[0], v[0] = uu[-1][-1], vv[-1][-1]            # Ansicht: ändert auch die Kurve in `stuecke`
        uu.append(u)
        vv.append(v)
    if fang is not None and wickel is None and not (_gleich(uu[-1][-1], uu[0][0]) and _gleich(vv[-1][-1], vv[0][0]))             and nah(uu[-1][-1], vv[-1][-1], uu[0][0], vv[0][0]):
        uu[-1][-1], vv[-1][-1] = uu[0][0], vv[0][0]
    return stuecke, np.concatenate(uu), np.concatenate(vv)


def flaeche_vorbereitet(B, surf, typ, schleifen, kurven, soll_a, tol, max_tol, rand_pkt, ecke=None, abb=None,
                        pruefen=True, kanten_pkt=None, schub=None, max_abw=0.05):
    """
    Fläche eines Gebiets mit vorab berechneten Parameterkurven (ohne ShapeFix).
    schleifen: Randschleifen aus _drahte, Einträge (start, ende, kante, vorwärts, kettennummer); kurven[kettennummer]
    = Kurvendaten aus _Baukasten; rand_pkt: Netzpunkte des Gebiets (für Schnittstellen der Abwicklung), kanten_pkt =
    (Anfangs-, Endpunkte) seiner Netzkanten (über eine Schnittstelle darf keine laufen); ecke(i) →
    TopoDS_Vertex des Netzpunkts i (für die Nahtkante); abb: eigene Abbildung (Ausgleichsfläche, BSplineAbbildung,
    Flächeninhalt an der fertigen Fläche gemessen); pruefen=False: ohne BRepCheck (der Aufrufer prüft viele Flächen
    gesammelt und parallel; info["kanten"] = Kanten mit neuer Parameterkurve, zum Entfernen beim Verwerfen).
    Läuft das Gebiet in einer periodischen Richtung ganz herum (zwei Randschleifen mit Umlaufzahl ±1, z. B. voller
    Zylinder zwischen zwei Kreisen), wird eine Nahtkante von einer Ecke der einen zu einer Ecke der anderen Schleife
    eingefügt (Parameterkurven C und C + 2π).
    Rückgabe (Fläche oder None, Info-Dict mit "grund" beim Scheitern). Die Fläche ist geprüft (BRepCheck), ihr
    Flächeninhalt aus dem Randintegral liegt höchstens max_abw (5 %) neben soll_a, die Kantentoleranzen sind ≤ max_tol.
    """
    from OCP.TopoDS import TopoDS, TopoDS_Face, TopoDS_Wire
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopExp import TopExp
    from OCP.BRepCheck import BRepCheck_Analyzer
    abb = abb or Abbildung(surf, typ)
    if abb.achsnah(rand_pkt, tol).any():
        return None, {"grund": "Pol/Achse im Gebiet"}
    schn = [None, None]
    wickel = None
    if abb.per_u or abb.per_v:
        u0, v0 = abb.uv(rand_pkt)
        ka = kb_ = None
        if kanten_pkt is not None:
            ka, kb_ = abb.uv(kanten_pkt[0]), abb.uv(kanten_pkt[1])
        for k, (per, w0) in enumerate(((abb.per_u, u0), (abb.per_v, v0))):
            if per:
                schn[k] = schnitt(w0, 0.05, None if ka is None else (ka[k], kb_[k]))
                if schn[k] is None:
                    if wickel is not None:
                        return None, {"grund": "läuft in u und v ganz herum"}
                    wickel, schn[k] = k, "stetig"
    for schl in schleifen:
        if schl[-1][1] != schl[0][0]:
            return None, {"grund": "Draht offen"}
    pk = {}
    for schl in schleifen:
        for a, b, e, vor, i in schl:
            if i not in pk:
                pk[i] = parameterkurve(abb, kurven[i], tuple(schn), tol)
    # springt eine Parameterkurve innerhalb ihrer Kante um mehr als π, läuft die Kante (und das Gebiet) über die
    # Schnittstelle herum – z. B. ein einzelner Kreis um die Kegelachse, dessen Gebiet die Spitze enthält, ohne dass eine
    # Netzecke auf der Achse liegt (Z11b: als „geschlossen“ angenommen, nach dem STEP-Lesen eine leere Fläche)
    for k in (0, 1):
        if wickel is None and isinstance(schn[k], float) and                 any(np.abs(np.diff((x[1], x[2])[k])).max(initial=0.0) > np.pi for x in pk.values()):
            wickel, schn[k] = k, "stetig"
            pk = {i: parameterkurve(abb, kurven[i], tuple(schn), tol) for i in pk}
    tol_max = max(x[3] for x in pk.values())
    zusammen = []
    for schl in schleifen:
        r = _schleife_uv(schl, pk, wickel, fang=(abb, tol) if abb.typ == "BSPLINE" else None)
        if r is None:
            return None, {"grund": "Draht in (u, v) nicht geschlossen"}
        zusammen.append(r)
    naht = None
    if wickel is not None and all(_gleich(u[-1], u[0]) and _gleich(v[-1], v[0]) for _, u, v in zusammen):
        # alle Schleifen ohne Umlauf: z. B. zwei Randkreise, die sich in einer Ecke berühren und in _drahte zu einer
        # Schleife verbunden wurden – der Rand ist in (u, v) schon geschlossen, eine Naht ist nicht nötig
        wickel = None
    if wickel is None:
        for _, u, v in zusammen:
            if not (_gleich(u[-1], u[0]) and _gleich(v[-1], v[0])):
                return None, {"grund": "Draht in (u, v) nicht geschlossen"}
        flaeche_uv = sum(randintegral(u, v, abb.jacobi) for _, u, v in zusammen)
    else:
        if ecke is None:
            return None, {"grund": "läuft ganz herum (ohne Ecken keine Naht)"}
        # Umlaufzahl je Schleife: genau eine +1 und eine −1, die übrigen 0 (Löcher)
        uml = [int(np.round(((u, v)[wickel][-1] - (u, v)[wickel][0]) / _ZWEI_PI)) for _, u, v in zusammen]
        if sorted(x for x in uml if x) != [-1, 1]:
            return None, {"grund": f"läuft ganz herum, Umlaufzahlen {uml}"}
        ia, ib = uml.index(1), uml.index(-1)
        naht = _naht(abb, schleifen, zusammen, ia, ib, wickel, schn, tol, ecke)
        if naht is None:
            return None, {"grund": "Naht nicht gebaut"}
        tol_max = max(tol_max, naht["d"])
        flaeche_uv = naht["flaeche"] + sum(randintegral(u, v, abb.jacobi) for j, (_, u, v) in enumerate(zusammen)
                                           if j not in (ia, ib))
    # Toleranzband um den Rand: Randlänge × gemessene Kantentoleranz (Kreisbogen der Kante gegen die Sehnen des Netzes –
    # bei kleinen Flächen sonst mehrere Prozent)
    rand_l = sum(float(np.linalg.norm(np.diff(kurve_punkte(kurven[i], np.asarray(kurven[i][-1], float)), axis=0),
                                      axis=1).sum()) for i in pk)
    band = rand_l * tol_max
    if schub is not None:
        # Kanten aus dem Kantenplan (B-STL-2a) liegen auf den Formen statt auf der Netzkette: ihr Abstand von der Kette
        # gehört zum Band (sonst scheitern Kleinstgebiete, deren Rand um wenige tol wandert, am Flächeninhalt)
        band += sum(float(np.linalg.norm(np.diff(kurve_punkte(kurven[i], np.asarray(kurven[i][-1], float)), axis=0),
                                         axis=1).sum()) * schub[i] for i in pk)
    # Kreisbögen: die Fläche zwischen Bogen und Sehnen (Netzkette) gehört zum Band – im groben Netz ist ein Bogen nur
    # durch wenige Punkte gegeben, die exakte Fläche ist um die Kreisabschnitte r²/2·(Δφ − sin Δφ) größer oder kleiner
    # als das Netzgebiet (B-STL-2b: Messhalterung grob, kleine Ebenen zwischen zwei Bögen bis 97 % daneben)
    for i in pk:
        if kurven[i][0] == "kreis":
            dphi = np.abs(np.diff(np.asarray(kurven[i][-1], float)))
            band += float((0.5 * kurven[i][4] ** 2 * (dphi - np.sin(dphi))).sum())
    info = {"flaeche_uv": flaeche_uv, "tol_max": tol_max, "naht": naht is not None, "band": band}
    abw = _abweichung(abs(flaeche_uv), soll_a, band) if abb.typ != "BSPLINE" else 0.0
    info["abw"] = abw
    if abw > max_abw:
        info["grund"] = "Flächeninhalt"
        return None, info
    if abb.typ == "BSPLINE":
        # Ausgleichsfläche: die Netzkanten am Rand sind Sehnen der wahren Fläche – eine Kante darf so weit neben der
        # Fläche liegen wie die Netzdreiecke selbst (größte Abweichung der Stützpunkte im Dreiecksinneren, B-STL-2b)
        max_tol = max(max_tol, 1.5 * getattr(abb, "abw_stuetzen", 0.0) + tol)
        info["max_tol"] = max_tol
    if tol_max > max_tol:
        info["grund"] = "Toleranz"
        return None, info
    # Material links der Ketten bezogen auf die Netznormale; negativer Inhalt in (u, v) = Flächennormale zeigt nach innen
    umkehr = flaeche_uv < 0
    F = TopoDS_Face()
    B.MakeFace(F, surf, TopLoc_Location(), tol)

    def draht(eintraege):
        w = TopoDS_Wire()
        B.MakeWire(w)
        for e, vor in (reversed(eintraege) if umkehr else eintraege):
            B.Add(w, e if vor != umkehr else TopoDS.Edge(e.Reversed()))
        w.Closed(True)
        B.Add(F, w)
    if naht is None:
        for schl in schleifen:
            draht([(x[2], x[3]) for x in schl])
    else:
        draht(naht["draht"])
        for j, schl in enumerate(schleifen):
            if j not in (naht["ia"], naht["ib"]):
                draht([(x[2], x[3]) for x in schl])
    aktualisiert = []
    for j, schl in enumerate(schleifen):
        for k, ((a, b, e, vor, i), (t, u, v)) in enumerate(zip(schl, zusammen[j][0])):
            if naht is not None and j == naht["ib"]:
                u, v = u + naht["versatz_je"][k][0], v + naht["versatz_je"][k][1]
            te = max(tol, 1.2 * pk[i][3])
            if abb.typ == "PLANE":
                # Ebene: keine eigene Parameterkurve – OCCT projiziert auf Ebenen selbst und exakt (ein Polygon in (u, v)
                # für einen Kreis verfälschte die Volumenintegration, Block mit Bohrung 5e-5, Z11b); nur die Toleranz
                B.UpdateEdge(e, te)
            else:
                B.UpdateEdge(e, geom2d_kurve(t, u, v), F, te)
                aktualisiert.append(e)
            # Ecke: nur ihr eigener Abstand zur Fläche (die Kantentoleranz ist die Sehnenabweichung in der Kantenmitte;
            # als Eckentoleranz machte sie winzige Nachbardreiecke ungültig, Z11b)
            tv = max(tol, 1.2 * pk[i][4])
            B.UpdateVertex(TopExp.FirstVertex_s(e), tv)
            B.UpdateVertex(TopExp.LastVertex_s(e), tv)
    if naht is not None:
        t, u, v = naht["pk"]
        du, dv = naht["periode"]
        c, c2 = geom2d_kurve(t, u, v), geom2d_kurve(t, u + du, v + dv)
        te = max(tol, 1.2 * naht["d"])
        tv = max(tol, 1.2 * naht["ende"])
        # die erste Kurve gilt für die Kante VORWÄRTS in der Fläche: im Draht läuft sie vorwärts mit C + Periode
        if umkehr:
            B.UpdateEdge(naht["kante"], c, c2, F, te)
        else:
            B.UpdateEdge(naht["kante"], c2, c, F, te)
        B.UpdateVertex(TopExp.FirstVertex_s(naht["kante"]), tv)
        B.UpdateVertex(TopExp.LastVertex_s(naht["kante"]), tv)
    if umkehr:
        F = TopoDS.Face(F.Reversed())
    if abb.typ == "BSPLINE":
        # Ausgleichsfläche: Flächeninhalt der fertigen Fläche gegen das Gebiet. Mit Genauigkeitsvorgabe: die
        # Standardintegration lag bei Flächen mit vielen Knoten bis 23 % daneben (B-STL-2b: 0,223 statt 0,289 mm²;
        # mit 1e-6 0,284, Netz der Fläche 0,290)
        from OCP.GProp import GProp_GProps
        from OCP.BRepGProp import BRepGProp
        gp_ = GProp_GProps()
        BRepGProp.SurfaceProperties_s(F, gp_, 1e-6)
        info["abw"] = _abweichung(gp_.Mass(), soll_a, band)
        if info["abw"] > max_abw:
            info["grund"] = "Flächeninhalt"
    info["kanten"] = aktualisiert + ([naht["kante"]] if naht is not None else [])
    if "grund" not in info and pruefen and not BRepCheck_Analyzer(F).IsValid():
        info["grund"] = "ungültig"
    if "grund" in info:
        for e in info["kanten"]:
            B.UpdateEdge(e, None, F, tol)          # Parameterkurven wieder entfernen (der Rückfall baut die Fläche neu)
        return None, info
    return F, info


def _naht(abb, schleifen, zusammen, ia, ib, wickel, schn, tol, ecke):
    """Nahtkante für ein ganz herumlaufendes Gebiet: von der Anfangsecke der Schleife A (Umlauf +1) zur nächstgelegenen
    Anfangsecke einer Kante der Schleife B (Umlauf −1); in (u, v) eine Strecke, in 3D deren Abbildung als Polygon
    (Endpunkte = Netzpunkte). Draht: A, Naht vorwärts (C + Periode), B ab der Nahtecke (um Periode verschoben), Naht
    rückwärts (C). None, wenn das nicht aufgeht."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.Geom import Geom_BSplineCurve
    from OCP.gp import gp_Pnt
    from OCP.collections import Array1_gp_Pnt, Array1_double, Array1_int
    sA, uA, vA = zusammen[ia]
    sB, uB, vB = zusammen[ib]
    schlA, schlB = schleifen[ia], schleifen[ib]
    # Anfangspunkte der Einträge von B (in Schleifenrichtung)
    starts = [(u[0], v[0]) if x[3] else (u[-1], v[-1]) for x, (t, u, v) in zip(schlB, sB)]
    pa = np.array([uA[0], vA[0]])
    best = None
    for k, (u, v) in enumerate(starts):
        q = np.array([u, v], float)
        q[wickel] = _nah(q[wickel], pa[wickel])
        dist = float(np.hypot(*(q - pa)))
        if best is None or dist < best[0]:
            best = (dist, k, q - np.array([u, v], float))
    _, kb, vers = best
    periode = np.zeros(2)
    periode[wickel] = _ZWEI_PI
    pb = np.array(starts[kb], float) + vers
    a_idx, b_idx = schlA[0][0], schlB[kb][0]
    n = 17
    s = np.linspace(0.0, 1.0, n)
    uv = pa[None, :] + s[:, None] * (pb - pa)[None, :]
    X = abb.punkt(uv[:, 0], uv[:, 1])
    for j, idx in ((0, a_idx), (-1, b_idx)):
        p = BRep_Tool.Pnt_s(ecke(idx))
        X[j] = [p.X(), p.Y(), p.Z()]
    sl = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(X, axis=0), axis=1))]
    if not np.all(np.diff(sl) > 0):
        return None
    sch = list(schn)
    sch[wickel] = "stetig"
    t, u, v, d, ende = parameterkurve(abb, ("polygon", X, sl), tuple(sch), tol)
    w = (u, v)[wickel]
    w += np.round((pa[wickel] - w[0]) / _ZWEI_PI) * _ZWEI_PI
    if not (_gleich(u[-1], pb[0]) and _gleich(v[-1], pb[1])):
        return None
    pol = Array1_gp_Pnt(1, n)
    kn = Array1_double(1, n)
    mu = Array1_int(1, n)
    for j in range(n):
        pol.SetValue(j + 1, gp_Pnt(*map(float, X[j])))
        kn.SetValue(j + 1, float(sl[j]))
        mu.SetValue(j + 1, 2 if j in (0, n - 1) else 1)
    me = BRepBuilderAPI_MakeEdge(Geom_BSplineCurve(pol, kn, mu, 1), ecke(a_idx), ecke(b_idx), 0.0, float(sl[-1]))
    if not me.IsDone():
        return None
    kante = me.Edge()
    # B ab der Nahtecke kb, um vers + Periode verschoben; die Einträge vor kb kommen ans Ende und um den Umlauf von B
    # (−Periode) weiter
    versatz = vers + periode
    umlauf_b = np.array([uB[-1] - uB[0], vB[-1] - vB[0]])
    versatz_je = [versatz + (umlauf_b if k < kb else 0.0) for k in range(len(schlB))]
    folge = list(range(kb, len(schlB))) + list(range(kb))
    teile = []
    for k in folge:
        x, (_, u_, v_) = schlB[k], sB[k]
        u_, v_ = (u_, v_) if x[3] else (u_[::-1], v_[::-1])
        teile.append((u_ + versatz_je[k][0], v_ + versatz_je[k][1]))
    ub_r = np.concatenate([x[0] for x in teile])
    vb_r = np.concatenate([x[1] for x in teile])
    for k in range(1, len(teile)):
        if not (_gleich(teile[k - 1][0][-1], teile[k][0][0]) and _gleich(teile[k - 1][1][-1], teile[k][1][0])):
            return None
    uu = np.r_[uA, u + periode[0], ub_r, u[::-1]]
    vv = np.r_[vA, v + periode[1], vb_r, v[::-1]]
    if not (_gleich(uu[-1], uu[0]) and _gleich(vv[-1], vv[0])):
        return None
    draht = [(x[2], x[3]) for x in schlA] + [(kante, True)] + [(schlB[k][2], schlB[k][3]) for k in folge] + [(kante, False)]
    return {"draht": draht, "kante": kante, "pk": (t, u, v), "periode": tuple(periode), "versatz_je": versatz_je,
            "ia": ia, "ib": ib, "d": d, "ende": ende, "flaeche": randintegral(uu, vv, abb.jacobi)}


class BSplineAbbildung:
    """Ausgleichsfläche (B-Spline Grad 3) über ein Gebiet für den Rückfall statt Einzeldreiecken. Parameter (u, v) =
    Abbildung `basis` (die erkannte Form mit ihrer Abwicklung, oder eine Ausgleichsebene bei Freiform); die Fläche
    S(u, v) wird nach dem kleinsten Quadrat an alle Netzecken des Gebiets angepasst (dünnbesetzte Normalgleichungen,
    leichte Glättung über zweite Differenzen des Kontrollnetzes), das Kontrollnetz wird verfeinert, bis alle Netzecken
    ≤ tol liegen. Schnittstelle `uv` / `punkt` / `jacobi` wie Abbildung (nicht periodisch).
    B-STL-2b: `stuetzen` = Punkte im Inneren der Netzdreiecke (`innen_stuetzen`), zusammen mit dem Gewicht
    STUETZ_GEWICHT · Zahl der Netzecken – sie füllen nur die Lücken zwischen weit auseinanderliegenden Ecken (ohne sie bog
    sich die Fläche zwischen den Ecken langer, dünner Dreiecke bis 4 000 tol weg, Flächeninhalt bis +117 %); `rand` =
    Punkte auf den Randkanten, Gewicht wie eine Netzecke (die Fläche liegt an den Kanten an). Geprüft wird weiter nur
    die Abweichung an den Netzecken (self.abw); self.abw_rand = größte Abweichung an `rand`."""
    typ = "BSPLINE"
    per_u = per_v = False
    STUETZ_GEWICHT = 0.1
    RAND_GEWICHT = 1.0
    GLAETTUNG = 1e-6

    def __init__(self, basis, schn, X, tol, n_max=40, stuetzen=None, rand=None, dreiecke=None):
        from scipy.interpolate import BSpline
        from scipy.sparse.linalg import spsolve
        import scipy.sparse as sp
        self.basis, self.schn = basis, schn
        X = np.asarray(X, float)
        n_rand = 0 if rand is None else len(rand)
        ausdehnung = float(np.ptp(X, axis=0).max())

        def daten(st):
            # Netzecken (Gewicht 1), Stützpunkte (zusammen STUETZ_GEWICHT · Ecken), Randpunkte (RAND_GEWICHT)
            teile, gew = [X], [np.ones(len(X))]
            if st is not None and len(st):
                teile.append(np.asarray(st, float))
                gew.append(np.full(len(st), self.STUETZ_GEWICHT * len(X) / len(st)))
            if n_rand:
                teile.append(np.asarray(rand, float))
                gew.append(np.full(n_rand, self.RAND_GEWICHT))
            Z_ = np.vstack(teile)
            return Z_, sp.diags(np.concatenate(gew)), len(Z_) - len(X) - n_rand
        # `dreiecke` (B-STL-2b): die Stützpunkte werden je Verfeinerung mit halber Knotenweite neu gesetzt – mit festem
        # Abstand (Ausdehnung / 40) lagen sie in großen Dreiecken neben vielen kleinen gröber als die Knoten, die Fläche
        # schlug dort aus (SSBAP: Flächeninhalt +20 %, Flächenelement bis 19-fach)
        h_st = ausdehnung / 40.0
        if dreiecke is not None:
            stuetzen = innen_stuetzen(dreiecke, h_st)
        Z, W, n_st = daten(stuetzen)
        u, v = self.uv(Z)
        self.ok = False
        self.grad = 3
        self.abw_rand = self.abw_stuetzen = 0.0
        ru, rv = np.ptp(u), np.ptp(v)
        if not (ru > 0 and rv > 0):
            return
        rand_ = 0.02
        self.u0, self.u1 = u.min() - rand_ * ru, u.max() + rand_ * ru
        self.v0, self.v1 = v.min() - rand_ * rv, v.max() + rand_ * rv
        n = max(4, min(n_max, int(np.sqrt(len(X) / 8.0))))
        self.abw = np.inf
        # Knotenzahl je Richtung nach der Ausdehnung in mm (B-STL-2b): gleich viele Knoten in beiden Richtungen legten sie
        # bei einem Gebiet von 30 × 6,6 mm quer 0,23 mm, längs 1 mm auseinander – zwischen den Randpunkten schwang die
        # Fläche bis 94 tol von der Kante weg
        su, sv = getattr(basis, "skala", (1.0, 1.0))
        lu, lv = ru * su, rv * sv
        if max(lu, lv) >= 4.0 * min(lu, lv):
            # langgestreckt (Seitenverhältnis ≥ 4): längs bis 96 Knoten (Komplex fein: Streifen 64 × 3 mm brauchte 48,
            # 70 × 13 mm 72); allgemein 64 kostete Messhalterung grob 193 statt 141 s für 1 899 statt 1 931 Flächen
            n_max = max(n_max, 96)
        while True:
            # die kurze Richtung mindestens n/3 (ein 64 × 3 mm langer Halbzylinder braucht quer mehr als 4 Knoten)
            kurz = max(4, int(np.ceil(n * min(lu, lv) / max(lu, lv, 1e-300))), int(np.ceil(n / 3)))
            nu, nv = (n, kurz) if lu >= lv else (kurz, n)
            if dreiecke is not None:
                h_n = max(0.5 * min(lu / max(nu - self.grad, 1), lv / max(nv - self.grad, 1)), ausdehnung / 400.0)
                if h_n < 0.9 * h_st:
                    h_st = h_n
                    Z, W, n_st = daten(innen_stuetzen(dreiecke, h_st))
                    u, v = self.uv(Z)
            tu = self._knoten(self.u0, self.u1, nu)
            tv = self._knoten(self.v0, self.v1, nv)
            Nu = BSpline.design_matrix(np.clip(u, self.u0, self.u1), tu, self.grad).tocsr()
            Nv = BSpline.design_matrix(np.clip(v, self.v0, self.v1), tv, self.grad).tocsr()
            A = _zeilen_kron(Nu, Nv)
            _, DtD, dd = _glaettung(nu, nv)
            AtW = (A.T @ W).tocsr()
            AtA = AtW @ A
            lam = self.GLAETTUNG * (AtA.diagonal().sum() / max(dd, 1e-300))
            M = (AtA + lam * DtD).tocsc()
            C = spsolve(M, AtW @ Z)
            if C.ndim == 1:
                C = C[:, None]
            r = np.linalg.norm(A @ C - Z, axis=1)
            abw = r[:len(X)].max()
            self.tu, self.tv, self.nu, self.nv, self.C, self.abw = tu, tv, nu, nv, C, float(abw)
            self.abw_rand = float(r[len(Z) - n_rand:].max()) if n_rand else 0.0
            self.abw_stuetzen = float(r[len(X):len(X) + n_st].max()) if n_st else 0.0
            if abw <= tol or n >= n_max:
                break
            n = min(n_max, int(np.ceil(1.5 * n)))
        # Knotenweite in mm (grob: Ausdehnung / Zahl der Knotenabschnitte): Teilung der Parameterkurven
        self.schritt = float(np.ptp(Z, axis=0).max()) / max(max(self.nu, self.nv) - self.grad, 1)
        self.ok = self.abw <= tol and np.all(np.isfinite(self.C))

    @staticmethod
    def _knoten(a, b, n, k=3):
        inner = np.linspace(a, b, n - k + 1)
        return np.r_[[a] * k, inner, [b] * k]

    def uv(self, X):
        u, v = self.basis.uv(X)
        if self.schn[0] is not None:
            u = abwickeln(u, self.schn[0])
        if self.schn[1] is not None:
            v = abwickeln(v, self.schn[1])
        return u, v

    def punkt(self, u, v):
        # eigene Auswertung der kubischen Basis (die dünnbesetzten Matrizen je Aufruf kosteten beim Flächenbau Messhalterung grob
        # den Großteil der Parameterkurven-Zeit)
        iu, bu = _basis3(np.clip(np.asarray(u, float), self.u0, self.u1), self.tu)
        iv, bv = _basis3(np.clip(np.asarray(v, float), self.v0, self.v1), self.tv)
        C = self.C.reshape(self.nu, self.nv, -1)
        S = np.zeros((len(iu), C.shape[2]))
        for a in range(4):
            for b in range(4):
                S += (bu[:, a] * bv[:, b])[:, None] * C[iu + a, iv + b]
        return S

    def jacobi(self, v):
        return np.ones_like(np.asarray(v, float))

    def achsnah(self, X, tol):
        return np.zeros(len(X), dtype=bool)

    def flaeche(self):
        """Geom_BSplineSurface mit demselben Kontrollnetz und denselben Knoten."""
        from OCP.Geom import Geom_BSplineSurface
        from OCP.gp import gp_Pnt
        from OCP.collections import Array2_gp_Pnt, Array1_double, Array1_int
        pol = Array2_gp_Pnt(1, self.nu, 1, self.nv)
        for i in range(self.nu):
            for j in range(self.nv):
                p = self.C[i * self.nv + j]
                pol.SetValue(i + 1, j + 1, gp_Pnt(float(p[0]), float(p[1]), float(p[2])))

        def knoten(t):
            w, mult = np.unique(t, return_counts=True)
            kn = Array1_double(1, len(w))
            mu = Array1_int(1, len(w))
            for i in range(len(w)):
                kn.SetValue(i + 1, float(w[i]))
                mu.SetValue(i + 1, int(mult[i]))
            return kn, mu
        ku, mu = knoten(self.tu)
        kv, mv = knoten(self.tv)
        return Geom_BSplineSurface(pol, ku, kv, mu, mv, self.grad, self.grad)


def _basis3(x, t):
    """Kubische B-Spline-Basis an x (Knotenvektor t mit vierfachen Enden): (erster Kontrollpunkt je x, (m, 4) Werte)
    nach Cox–de Boor."""
    n = len(t) - 4
    s = np.clip(np.searchsorted(t, x, side="right") - 1, 3, n - 1)
    N = np.zeros((len(x), 4))
    N[:, 0] = 1.0
    links = np.zeros((len(x), 4))
    rechts = np.zeros((len(x), 4))
    for j in range(1, 4):
        links[:, j] = x - t[s + 1 - j]
        rechts[:, j] = t[s + j] - x
        rest = np.zeros(len(x))
        for r in range(j):
            nen = rechts[:, r + 1] + links[:, j - r]
            tmp = np.divide(N[:, r], nen, out=np.zeros(len(x)), where=nen != 0)
            N[:, r] = rest + rechts[:, r + 1] * tmp
            rest = links[:, j - r] * tmp
        N[:, j] = rest
    return s - 3, N


def _zeilen_kron(Nu, Nv):
    """Zeilenweises Kronecker-Produkt zweier dünnbesetzter Basismatrizen (je Punkt Nu_i · Nv_j, Spalte i·nv + j)."""
    import scipy.sparse as sp
    Nu, Nv = Nu.tocsr(), Nv.tocsr()
    m = Nu.shape[0]
    ku = np.diff(Nu.indptr)
    kv = np.diff(Nv.indptr)
    assert np.all(ku == ku[0]) and np.all(kv == kv[0])
    a, b = ku[0], kv[0]
    iu = Nu.indices.reshape(m, a)
    du = Nu.data.reshape(m, a)
    iv = Nv.indices.reshape(m, b)
    dv = Nv.data.reshape(m, b)
    spalten = (iu[:, :, None] * Nv.shape[1] + iv[:, None, :]).reshape(m, -1)
    werte = (du[:, :, None] * dv[:, None, :]).reshape(m, -1)
    zeilen = np.repeat(np.arange(m), a * b)
    return sp.csr_matrix((werte.ravel(), (zeilen, spalten.ravel())), shape=(m, Nu.shape[1] * Nv.shape[1]))


_DIFF_SPEICHER = {}


def _glaettung(nu, nv):
    """(D, DᵀD, Summe D²) der zweiten Differenzen je Netzgröße (einmal gerechnet; der Aufbau kostete beim Flächenbau
    Messhalterung grob 1,8 s)."""
    w = _DIFF_SPEICHER.get((nu, nv))
    if w is None:
        D = _zweite_differenzen(nu, nv)
        w = _DIFF_SPEICHER[(nu, nv)] = (D, (D.T @ D).tocsr(), float(D.multiply(D).sum()))
    return w


def _zweite_differenzen(nu, nv):
    """Glättung: zweite Differenzen des Kontrollnetzes in beiden Richtungen."""
    import scipy.sparse as sp

    def d2(n):
        return sp.diags([np.ones(n - 2), -2 * np.ones(n - 2), np.ones(n - 2)], [0, 1, 2], shape=(n - 2, n))
    return sp.vstack([sp.kron(d2(nu), sp.identity(nv)), sp.kron(sp.identity(nu), d2(nv))]).tocsr()


class Ebenenabbildung:
    """(u, v) = Koordinaten in der Ausgleichsebene eines Freiform-Gebiets (nur, wenn das Gebiet darüber eindeutig ist:
    alle Dreiecksnormalen zur Ebenennormale geneigt < 75°)."""
    per_u = per_v = False

    def __init__(self, X, N):
        c = X.mean(axis=0)
        _, _, Vt = np.linalg.svd(X - c, full_matrices=False)
        n = Vt[2]
        if (N @ n).mean() < 0:
            n = -n
        grenze = np.cos(np.radians(75.0))
        if not np.all(N @ n > grenze):
            # B-STL-2b: Richtung mit dem kleinsten größten Winkel zu allen Dreiecksnormalen (schrittweise zur
            # ungünstigsten Normale gezogen) – über der Hauptachse waren gewölbte Gebiete bis 105° geneigt, über dieser
            # Richtung ≤ 75° (Messhalterung grob: 6 Gebiete, darunter zwei Ringe)
            d = N.sum(axis=0)
            d = d / max(np.linalg.norm(d), 1e-300)
            for schritt in np.geomspace(0.2, 0.002, 120):
                d = d + schritt * (N[int(np.argmin(N @ d))] - d)
                d = d / max(np.linalg.norm(d), 1e-300)
            if (N @ d).min() > (N @ n).min():
                n = d
        e1 = Vt[0] - (Vt[0] @ n) * n
        if np.linalg.norm(e1) < 1e-6:
            e1 = Vt[1] - (Vt[1] @ n) * n
        e1 = e1 / np.linalg.norm(e1)
        self.c, self.ex, self.ey, self.n = c, e1, np.cross(n, e1), n
        self.eindeutig = bool(np.all(N @ n > grenze))

    def uv(self, X):
        q = np.asarray(X, float) - self.c
        return q @ self.ex, q @ self.ey


class Netzabbildung:
    """(u, v) aus einer Abwicklung des Gebietsnetzes selbst (B-STL-2b), für Gebiete, die über keiner Ebene eindeutig
    sind: Rand nach Bogenlänge auf den Einheitskreis, innere Ecken als Mittelwert-Koordinaten ihrer Nachbarn (Gewichte
    nach Floater 2003, „Mean value coordinates“, stets positiv). Ein Ring (zwei Randschleifen) bekommt den kürzeren Rand
    gegenläufig auf einen inneren Kreis. ok = False bei anderer Topologie oder umgeklappten Dreiecken. uv(X) beliebiger
    Punkte: nächster Punkt im Gebietsnetz, baryzentrisch."""
    per_u = per_v = False

    def __init__(self, P, T):
        import scipy.sparse as sp
        from scipy.sparse.linalg import spsolve
        from scipy.spatial import cKDTree
        self.ok = False
        ecken, Tl = np.unique(T, return_inverse=True)
        Tl = Tl.reshape(-1, 3)
        V = np.asarray(P, float)[ecken]
        n = len(V)
        # Randkanten mit Richtung wie in den Dreiecken → Schleifen
        E = np.vstack([Tl[:, [0, 1]], Tl[:, [1, 2]], Tl[:, [2, 0]]])
        sk = np.sort(E, axis=1)
        kanten, inv, cnt = np.unique(sk, axis=0, return_inverse=True, return_counts=True)
        R = E[cnt[inv.ravel()] == 1]
        if len(R) < 3 or len(np.unique(R[:, 0])) != len(R):
            return
        nach = dict(zip(R[:, 0].tolist(), R[:, 1].tolist()))
        schleifen, frei = [], set(nach)
        while frei:
            a = frei.pop()
            s_ = [a]
            b = nach[a]
            while b != a:
                if b not in frei:
                    return
                frei.discard(b)
                s_.append(b)
                b = nach[b]
            schleifen.append(np.array(s_))
        chi = n - len(kanten) + len(Tl)
        if not ((len(schleifen) == 1 and chi == 1) or (len(schleifen) == 2 and chi == 0)):
            return

        def laenge(s_):
            return float(np.linalg.norm(V[np.roll(s_, -1)] - V[s_], axis=1).sum())
        schleifen.sort(key=lambda s_: -laenge(s_))
        uv = np.zeros((n, 2))
        fest = np.zeros(n, dtype=bool)
        aussen = schleifen[0]
        d = np.linalg.norm(V[np.roll(aussen, -1)] - V[aussen], axis=1)
        phi = 2 * np.pi * np.r_[0.0, np.cumsum(d)[:-1]] / d.sum()
        uv[aussen] = np.c_[np.cos(phi), np.sin(phi)]
        fest[aussen] = True
        if len(schleifen) == 2:
            # Ring: beide Ränder nach dem Winkel um die Ringachse (Richtung, zu der die Dreiecksnormalen quer stehen) –
            # nach Bogenlänge passten die Ränder nicht zueinander, Dreiecke klappten um (Messhalterung grob, Band ohne innere Ecken)
            innen = schleifen[1]
            Nt = np.cross(V[Tl[:, 1]] - V[Tl[:, 0]], V[Tl[:, 2]] - V[Tl[:, 0]])
            achse = np.linalg.svd(Nt, full_matrices=False)[2][2]
            c0 = V.mean(axis=0)
            e1 = np.linalg.svd(V - c0 - np.outer((V - c0) @ achse, achse), full_matrices=False)[2][0]
            e2 = np.cross(achse, e1)
            w = np.arctan2((V - c0) @ e2, (V - c0) @ e1)
            rho = float(np.clip(laenge(innen) / laenge(aussen), 0.2, 0.8))
            uv[aussen] = np.c_[np.cos(w[aussen]), np.sin(w[aussen])]
            uv[innen] = rho * np.c_[np.cos(w[innen]), np.sin(w[innen])]
            fest[innen] = True
        # Mittelwert-Gewichte: Ecke i im Dreieck (i, j, k) mit Winkel θ_i trägt tan(θ_i/2)/|x_j − x_i| zu w_ij bei
        zeilen, spalten, werte = [], [], []
        for r in range(3):
            i, j, k = Tl[:, r], Tl[:, (r + 1) % 3], Tl[:, (r + 2) % 3]
            a_, b_ = V[j] - V[i], V[k] - V[i]
            la, lb = np.linalg.norm(a_, axis=1), np.linalg.norm(b_, axis=1)
            th = np.arccos(np.clip(np.einsum("ij,ij->i", a_, b_) / np.maximum(la * lb, 1e-300), -1.0, 1.0))
            t2 = np.tan(0.5 * th)
            for m, l_ in ((j, la), (k, lb)):
                zeilen.append(i)
                spalten.append(m)
                werte.append(t2 / np.maximum(l_, 1e-300))
        W = sp.csr_matrix((np.concatenate(werte), (np.concatenate(zeilen), np.concatenate(spalten))), shape=(n, n))
        innere = np.nonzero(~fest)[0]
        if len(innere):
            L = (sp.diags(np.asarray(W.sum(axis=1)).ravel()) - W).tocsr()
            rhs = -(L[innere][:, np.nonzero(fest)[0]] @ uv[fest])
            uv[innere] = np.asarray(spsolve(L[innere][:, innere].tocsc(), rhs)).reshape(-1, 2)
        Q = uv[Tl]
        a_, b_ = Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0]
        fl = a_[:, 0] * b_[:, 1] - a_[:, 1] * b_[:, 0]
        if not (np.all(np.isfinite(uv)) and (np.all(fl > 0) or np.all(fl < 0))):
            return
        self.V, self.T, self.uv_ecken = V, Tl, uv
        self._baum = cKDTree(V[Tl].mean(axis=1))
        self.ok = True

    def uv(self, X):
        X = np.atleast_2d(np.asarray(X, float))
        # Kandidaten: alle Dreiecke kleiner Gebiete, sonst die 64 nächsten Mitten (bei langen, dünnen Dreiecken liegt die
        # Mitte des richtigen Dreiecks oft weiter weg als andere – falsches (u, v), Kante bis 1 000 tol neben der Fläche)
        k = len(self.T) if len(self.T) <= 400 else 64
        _, kand = self._baum.query(X, k=k)
        kand = np.asarray(kand).reshape(len(X), k)
        best_d = np.full(len(X), np.inf)
        best_w = np.zeros((len(X), 3))
        best_t = np.zeros(len(X), dtype=np.int64)
        for c in range(k):
            t = kand[:, c]
            A_, B_, C_ = (self.V[self.T[t, r]] for r in range(3))
            w = _baryzentrisch_geklemmt(X, A_, B_, C_)
            d = np.linalg.norm(X - (w[:, :1] * A_ + w[:, 1:2] * B_ + w[:, 2:] * C_), axis=1)
            besser = d < best_d
            best_d[besser], best_w[besser], best_t[besser] = d[besser], w[besser], t[besser]
        uv = np.einsum("ij,ijk->ik", best_w, self.uv_ecken[self.T[best_t]])
        return uv[:, 0], uv[:, 1]


def _baryzentrisch_geklemmt(X, A, B, C):
    """Baryzentrische Koordinaten des nächsten Punkts im Dreieck (A, B, C) zu X (je Zeile; außerhalb: auf den Kanten)."""
    ab, ac, ap = B - A, C - A, X - A
    d00, d01, d11 = (ab * ab).sum(1), (ab * ac).sum(1), (ac * ac).sum(1)
    d20, d21 = (ap * ab).sum(1), (ap * ac).sum(1)
    den = np.maximum(d00 * d11 - d01 * d01, 1e-300)
    v = (d11 * d20 - d01 * d21) / den
    w = (d00 * d21 - d01 * d20) / den
    out = np.c_[1.0 - v - w, v, w]
    innen = (out >= 0).all(axis=1)
    if not innen.all():
        bestes = np.full(len(X), np.inf)
        res = np.zeros((len(X), 3))
        for P0, P1, i0, i1 in ((A, B, 0, 1), (B, C, 1, 2), (C, A, 2, 0)):
            e = P1 - P0
            s = np.clip(((X - P0) * e).sum(1) / np.maximum((e * e).sum(1), 1e-300), 0.0, 1.0)
            d = np.linalg.norm(X - (P0 + s[:, None] * e), axis=1)
            r = np.zeros((len(X), 3))
            r[:, i0] = 1.0 - s
            r[:, i1] += s
            besser = d < bestes
            res[besser], bestes[besser] = r[besser], d[besser]
        out[~innen] = res[~innen]
    return out


def ausgleichsflaeche(basis, schn, X, tol, stuetzen=None, rand=None, dreiecke=None):
    """BSplineAbbildung über die Netzecken X (None, wenn die Abweichung tol nicht erreicht wird)."""
    try:
        b = BSplineAbbildung(basis, schn, X, tol, stuetzen=stuetzen, rand=rand, dreiecke=dreiecke)
    except Exception:                                    # noqa: BLE001 – singulär o. ä. → kein Rückfall über B-Spline
        return None
    return b if b.ok else None


def innen_stuetzen(V, h, k_max=64, kanten_teilung=3):
    """Stützpunkte im Inneren der Netzdreiecke V (m, 3, 3) für die Ausgleichsfläche (B-STL-2b): je Dreieck ein
    baryzentrisches Gitter mit k = ⌈längste Kante / h⌉ Teilungen (höchstens k_max) ohne die Ecken; k = 1: die Mitte.
    Dazu auf jeder Dreieckskante Punkte im Abstand h / kanten_teilung (höchstens 256 je Kante): längs langer, dünner
    Dreiecke lagen die Knoten sonst dichter als die Stützpunkte, die Fläche schwang dazwischen (Streifen 70 mm, Kante
    bis 177 tol neben der Fläche)."""
    V = np.asarray(V, float)
    teile = []
    if kanten_teilung:
        for r in range(3):
            A_, B_ = V[:, r], V[:, (r + 1) % 3]
            ke = np.clip(np.ceil(np.linalg.norm(B_ - A_, axis=1) * kanten_teilung / max(h, 1e-300)).astype(int), 1, 256)
            for kk in np.unique(ke).tolist():
                if kk < 2:
                    continue
                s_ = np.arange(1, kk) / kk
                sel = ke == kk
                teile.append((A_[sel][:, None] + s_[None, :, None] * (B_[sel] - A_[sel])[:, None]).reshape(-1, 3))
    L = np.linalg.norm(V - np.roll(V, 1, axis=1), axis=2).max(axis=1)
    k = np.clip(np.ceil(L / max(h, 1e-300)).astype(int), 1, k_max)
    for kk in np.unique(k).tolist():
        if kk == 1:
            Bz = np.array([[1.0, 1.0, 1.0]]) / 3.0
        else:
            i, j = np.meshgrid(np.arange(kk + 1), np.arange(kk + 1), indexing="ij")
            m = (i + j) <= kk
            Bz = np.c_[i[m], j[m], kk - i[m] - j[m]] / kk
            Bz = Bz[Bz.max(axis=1) < 1.0 - 1e-9]
        teile.append(np.einsum("bk,tkd->tbd", Bz, V[k == kk]).reshape(-1, 3))
    return np.vstack(teile)


def rand_stuetzen(kurven, h):
    """Punkte auf den Randkanten (Kurvendaten aus _Baukasten), je Kantenstück ⌈Länge / h⌉ Teilungen (höchstens 64)."""
    teile = []
    for kurve in kurven:
        t = np.asarray(kurve[-1], float)
        if len(t) < 2:
            continue
        X = kurve_punkte(kurve, t)
        L = np.linalg.norm(np.diff(X, axis=0), axis=1)
        k = np.clip(np.ceil(L / max(h, 1e-300)).astype(int), 1, 64)
        tt = np.concatenate([t[i] + (t[i + 1] - t[i]) * np.arange(k[i]) / k[i] for i in range(len(t) - 1)] + [t[-1:]])
        teile.append(kurve_punkte(kurve, tt))
    return np.vstack(teile) if teile else np.zeros((0, 3))
