"""Auftrag + Tet10-Netz → CalculiX-Eingabe (.inp), eine Datei je Lastfall (PR1-Gerüst, PR2 vollständig; Doku 51 § 3–5).

Aufbau einer Datei:  *NODE (Netz, dazu Hilfsknoten der starren Kopplungen und Gleichungen) · *ELEMENT C3D10 je Bauteil
(ELSET T<k>) · Federn SPRING1 (elastische Lager) · Knotengruppen der Bauteile (NT<k>) und der Lager/Lasten (F<n>) ·
*RIGID BODY · Werkstoffe M<k> und *SOLID SECTION · Anfangstemperatur 0 · je Lastschritt ein *STEP.
In jedem Schritt stehen alle Lasten mit ihrem Gesamtwert dieses Schritts (Wert im Lastfall × Faktor des Schritts,
Regeln des Rapid-Modus: load_case_table.bc_in_case, bc_arten.schritt_faktor). Geschrieben wird mit OP=MOD (Standard):
derselbe Knoten bzw. dieselbe Elementseite bekommt den neuen Gesamtwert, CalculiX rampt innerhalb des Schritts vom alten
auf den neuen Wert. Eine Last mit Faktor 0 wird als 0 geschrieben (nicht weggelassen), sobald sie in einem Schritt wirkt.

Lager und vorgegebene Verschiebungen (PR2): jede Randbedingung liefert je Knoten Zeilen a·u = Σ c_h·w_h (a: Richtung,
w_h: vorgegebener Wert der Randbedingung h im Schritt). Je Knoten werden alle Zeilen zusammen in die reduzierte
Stufenform gebracht (volle Pivotsuche): eine Zeile mit nur einer Richtung wird *BOUNDARY (Wert je Schritt), eine Zeile
mit mehreren Richtungen *EQUATION (erste Richtung abhängig; ein inhomogener Anteil über einen Hilfsknoten, dessen
Freiheitsgrad 1 je Schritt vorgegeben wird). So gibt es keine Kaskaden (abhängige Freiheitsgrade erscheinen in keiner
anderen Gleichung) und keine Widersprüche an Kanten zweier Lager. Gleitlager eben: Normale der Fläche; gekrümmt: Normale
je Knoten (gemittelt aus den Tri6 an den Knotenstellen); Zylinderlager: radial/tangential/axial je Knoten (Achse aus den
Knoten angepasst); elastisch: SPRING1 je Knoten und Richtung, k = Bettung · Knotenfläche (konsistente Flächenanteile).
Gelenk und starre Kopplung: *RIGID BODY (REF NODE = Bezugspunkt, ROT NODE = Drehungen).
Starres Bauteil (UA6, Werkstoff „starr“): *RIGID BODY über alle Knoten des Bauteils; die Zeilen seiner Lager und
vorgegebenen Verschiebungen werden über u = u_r + θ × (x − x_r) auf Bezugs- und Drehknoten umgeschrieben und dort
gemeinsam in die Stufenform gebracht (höchstens sechs Zeilen, *BOUNDARY bzw. *EQUATION über beide Knoten).
Wegvorgabe „frei“ je Lastschritt (OP2/B3, wie Rapid): die Stufenform wird je Schritt ohne die freien Richtungen gebildet;
fällt dabei ein gesperrter Freiheitsgrad weg, schreibt der Schritt *BOUNDARY, OP=NEW mit allen übrigen Sperren. Die
Gleichungen (*EQUATION) gelten im ganzen Modell – ändern sie sich mit „frei“, meldet der Übersetzer NichtUebersetzt.

Flächenlasten mit Verteilung (Moment, Fernlast, Lagerlast, Punkt-/Kantenlast) werden wie im Rapid-Modus als
Spannungsvektor t(x) auf der Fläche angesetzt und konsistent auf die Tri6-Knoten verteilt (6-Punkt-Gauß); Resultierende
und Moment sind mit derselben Quadratur exakt.

Knotenreihenfolge des Netzes: C3D10 = VTK QUADRATIC_TETRA (Ecken 1–4, Kanten 12, 23, 31, 14, 24, 34); Tri6 der Flächen:
Ecken a, b, c, dann Kanten ab, bc, ca. Gmsh liefert die letzten beiden Mittelknoten des Tetraeders vertauscht – der
Vernetzer ordnet um (ORD_GMSH_CCX).
"""
import os
from dataclasses import dataclass, field

import numpy as np

from src.bc_arten import Art, LAGER_FEST, fernpunkt_sperre, schritt_faktor, schritt_frei
from src.bc_arten import (ZYLINDER_STREUUNG_MAX, ACHSE_AUS_ZYLINDER, achse_fehlt_text, achsen_aus_richtung, fernpunkt_achsen,
                          migriere, rechenart, zylinder_abweichung)
from src.praezise import ccx_lauf as CL
from src.praezise.auftrag import (AuftragFehler, KONTAKT_INKREMENT, KONTAKT_UEBERSETZUNG, NL_INKREMENT,
                                  NL_INKREMENT_VERLAUF, UEBERSETZUNG, uebersetzung)

ORD_GMSH_CCX = np.array([0, 1, 2, 3, 4, 5, 6, 7, 9, 8])
# Seiten des C3D10 in CalculiX: S1 = 1-2-3, S2 = 1-4-2, S3 = 2-4-3, S4 = 3-4-1 (Eckknoten, 0-basiert)
SEITEN_ECKEN = np.array([[0, 1, 2], [0, 3, 1], [1, 3, 2], [2, 3, 0]])
_EBEN_TOL = 1e-6                     # Abweichung der Dreiecksnormalen von der mittleren Normalen (1 − cos)
_NULL = 1e-10                        # Koeffizient einer Zwangsbedingung gilt als 0
T_STANDARD = 23.0                    # °C: Knotentemperatur von Bauteilen ohne Temperaturdaten, wenn andere welche haben
# 6-Punkt-Gauß auf dem Dreieck (Gewichte für die Fläche ½)
_GAUSS_RS = np.array([[0.445948490915965, 0.445948490915965], [0.445948490915965, 0.108103018168070],
                      [0.108103018168070, 0.445948490915965], [0.091576213509771, 0.091576213509771],
                      [0.091576213509771, 0.816847572980459], [0.816847572980459, 0.091576213509771]])
_GAUSS_W = np.array([0.223381589678011] * 3 + [0.109951743655322] * 3) / 2
_TRI6_RS = np.array([[0, 0], [1, 0], [0, 1], [0.5, 0], [0.5, 0.5], [0, 0.5]], float)   # Knotenstellen des Tri6


class NichtUebersetzt(AuftragFehler):
    """Randbedingung/Option noch nicht übersetzt (Text nennt das Paket)."""


def _tri6_form(r, s):
    """Formfunktionen und Ableitungen des Tri6 an (r, s): N (6,), dN/dr (6,), dN/ds (6,)."""
    t = 1 - r - s
    N = np.array([t * (2 * t - 1), r * (2 * r - 1), s * (2 * s - 1), 4 * t * r, 4 * r * s, 4 * s * t])
    dNr = np.array([-(4 * t - 1), 4 * r - 1, 0, 4 * (t - r), 4 * s, -4 * s])
    dNs = np.array([-(4 * t - 1), 0, 4 * s - 1, -4 * r, 4 * r, 4 * (t - s)])
    return N, dNr, dNs


@dataclass
class Netz:
    """Tet10-Netz mit Flächengruppen. Indizes 0-basiert."""
    knoten: np.ndarray                                    # (n, 3) mm
    tets: np.ndarray                                      # (m, 10) Reihenfolge C3D10/VTK
    tet_teil: np.ndarray                                  # (m,) Bauteilindex
    flaechen_tri: dict = field(default_factory=dict)      # Programmflächennummer → (k, 6) Tri6
    # Vorspannschnitt (PR6): Schlüssel der Schraube → {"paare": (k, 2) Knoten [unten, oben], "normale": (3,) von unten
    # nach oben}. Die Knoten der Schnittfläche sind getrennt (Netz.schnitt_trennen): oben eigene Knoten
    schnitte: dict = field(default_factory=dict)

    @property
    def n_fhg(self):
        return 3 * len(self.knoten)

    def speichern(self, pfad):
        namen = sorted(self.schnitte)
        np.savez_compressed(pfad, knoten=self.knoten, tets=self.tets, tet_teil=self.tet_teil,
                            fl_nr=np.array(sorted(self.flaechen_tri), dtype=np.int64),
                            sc_namen=np.array(namen, dtype=str),
                            **{f"fl_{k}": v for k, v in self.flaechen_tri.items()},
                            **{f"sc_{i}": self.schnitte[n]["paare"] for i, n in enumerate(namen)},
                            **{f"scn_{i}": self.schnitte[n]["normale"] for i, n in enumerate(namen)})
        return pfad

    @classmethod
    def laden(cls, pfad):
        with np.load(pfad) as d:
            sc = ({str(n): {"paare": d[f"sc_{i}"], "normale": d[f"scn_{i}"]} for i, n in enumerate(d["sc_namen"])}
                  if "sc_namen" in d else {})
            return cls(knoten=d["knoten"], tets=d["tets"], tet_teil=d["tet_teil"],
                       flaechen_tri={int(k): d[f"fl_{int(k)}"] for k in d["fl_nr"]}, schnitte=sc)

    def schnitt_trennen(self, schluessel, tri, punkt, normale, teil):
        """Vorspannschnitt (PR6) auftrennen: die Knoten der Schnittdreiecke `tri` bekommen für alle Elemente des Bauteils
        auf der Seite +n eine eigene Kopie – auch für Elemente, die die Schnittfläche nur mit einer Kante oder Ecke
        berühren (sonst bliebe über sie eine Brücke; CalculiX trennt bei *PRE-TENSION SECTION nur Elemente mit einer
        Seite auf der Fläche: Hülse statt −42 nur −1,4 MPa, Doku 33 „PR6“). Dreiecke der Programmflächen auf der Seite
        +n folgen. Ergebnis in `schnitte[schluessel]`."""
        n = np.asarray(normale, float)
        n = n / np.linalg.norm(n)
        alt = np.unique(np.asarray(tri))
        neu = np.arange(len(self.knoten), len(self.knoten) + len(alt))
        ersatz = np.full(len(self.knoten), -1, np.int64)
        ersatz[alt] = neu
        c = self.knoten[self.tets[:, :4]].mean(axis=1)
        oben = (self.tet_teil == teil) & ((c - np.asarray(punkt, float)) @ n > 0) & np.any(ersatz[self.tets] >= 0, axis=1)
        t = self.tets[oben]
        self.tets[oben] = np.where(ersatz[t] >= 0, ersatz[t], t)
        for nr, ft in self.flaechen_tri.items():
            cm = self.knoten[ft[:, :3]].mean(axis=1)
            sel = ((cm - np.asarray(punkt, float)) @ n > 0) & np.any(ersatz[ft] >= 0, axis=1)
            if sel.any():
                f2 = ft.copy()
                f2[sel] = np.where(ersatz[ft[sel]] >= 0, ersatz[ft[sel]], ft[sel])
                self.flaechen_tri[nr] = f2
        self.knoten = np.vstack([self.knoten, self.knoten[alt]])
        self._fkey = None
        self.schnitte[str(schluessel)] = {"paare": np.column_stack([alt, neu]), "normale": n}

    # ------------------------------------------------------------------ Flächen
    def tri6(self, nummern):
        ts = [self.flaechen_tri[n] for n in nummern if n in self.flaechen_tri and len(self.flaechen_tri[n])]
        if not ts:
            raise AuftragFehler(f"Fläche(n) {list(nummern)} haben kein Netz (Zuordnung Gmsh ↔ Programm prüfen).")
        return np.vstack(ts)

    def knoten_von(self, nummern):
        return np.unique(self.tri6(nummern))

    def _seiten_schluessel(self):
        if getattr(self, "_fkey", None) is None:
            n = len(self.knoten)
            e = np.sort(self.tets[:, SEITEN_ECKEN].reshape(-1, 3), axis=1).astype(np.int64)
            self._fkey = (e[:, 0] * n + e[:, 1]) * n + e[:, 2]
            self._fsort = np.argsort(self._fkey, kind="stable")
        return self._fkey, self._fsort

    def elementseiten(self, nummern):
        """(Element 0-basiert, Seite 1–4) je Dreieck der Flächen (Außenflächen: genau ein Element; Fuge zweier
        gemeinsam vernetzter Bauteile: das erste)."""
        tri = np.sort(self.tri6(nummern)[:, :3], axis=1).astype(np.int64)
        n = len(self.knoten)
        key = (tri[:, 0] * n + tri[:, 1]) * n + tri[:, 2]
        fkey, fsort = self._seiten_schluessel()
        ks = fkey[fsort]
        lo = np.searchsorted(ks, key, "left")
        if np.any(lo >= len(ks)) or np.any(ks[np.minimum(lo, len(ks) - 1)] != key):
            raise AuftragFehler(f"Flächen {list(nummern)}: Dreiecke passen nicht zu den Tetraedern (Netz fehlerhaft).")
        k = fsort[lo]
        return k // 4, k % 4 + 1

    def dreiecke_normalen(self, nummern):
        """Flächennormalen je Dreieck (Länge = 2·Inhalt), nach außen gerichtet (vom Element weg)."""
        tri = self.tri6(nummern)
        p = self.knoten[tri[:, :3]]
        nv = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        el, _ = self.elementseiten(nummern)
        c_el = self.knoten[self.tets[el, :4]].mean(axis=1)
        innen = np.einsum("ij,ij->i", p.mean(axis=1) - c_el, nv) < 0
        nv[innen] *= -1
        return nv

    def ebene_normale(self, nummern):
        """Außennormale einer ebenen Fläche, sonst None."""
        nv = self.dreiecke_normalen(nummern)
        n = nv.sum(axis=0)
        n /= np.linalg.norm(n)
        cos = (nv @ n) / np.linalg.norm(nv, axis=1)
        return n if np.all(1.0 - cos <= _EBEN_TOL) else None

    def quadratur(self, nummern):
        """Gaußpunkte der Flächen: (tri (k,6), N (6,6) je Gaußpunkt, X (k,6,3), n (k,6,3) Außennormale, wJ (k,6))."""
        tri = self.tri6(nummern)
        Xk = self.knoten[tri]
        vz = np.sign(np.einsum("ij,ij->i", np.cross(Xk[:, 1] - Xk[:, 0], Xk[:, 2] - Xk[:, 0]),
                               self.dreiecke_normalen(nummern)))
        N_, X, n, wJ = [], [], [], []
        for (r, s), w in zip(_GAUSS_RS, _GAUSS_W):
            N, dNr, dNs = _tri6_form(r, s)
            c = np.cross(np.einsum("k,ikj->ij", dNr, Xk), np.einsum("k,ikj->ij", dNs, Xk))
            J = np.linalg.norm(c, axis=1)
            N_.append(N)
            X.append(np.einsum("k,ikj->ij", N, Xk))
            n.append(vz[:, None] * c / J[:, None])
            wJ.append(w * J)
        return tri, np.array(N_), np.stack(X, 1), np.stack(n, 1), np.stack(wJ, 1)

    def knotenlasten_feld(self, nummern, spannung):
        """Flächenlast t(x) [MPa] konsistent auf die Tri6-Knoten: spannung(X, n, wJ) → t (k, 6, 3) an den Gaußpunkten.
        Rückgabe: (Knoten mit Kraft, Kräfte (·, 3) N, Inhalt mm²)."""
        tri, N, X, n, wJ = self.quadratur(nummern)
        t = np.asarray(spannung(X, n, wJ), float)
        f = np.zeros((len(self.knoten), 3))
        for g in range(len(N)):
            np.add.at(f, tri, (wJ[:, g, None, None] * N[g][None, :, None]) * t[:, g, None, :])
        nz = np.nonzero(np.any(f != 0.0, axis=1))[0]
        return nz, f[nz], float(wJ.sum())

    def knotenlasten(self, nummern, F):
        """Gesamtkraft F (N) als gleichmäßige Flächenlast, konsistent auf die Tri6-Knoten verteilt (6-Punkt-Gauß)."""
        F = np.asarray(F, float)
        A = float(self.quadratur(nummern)[4].sum())
        nz, f, inhalt = self.knotenlasten_feld(nummern, lambda X, n, wJ: np.broadcast_to(F / A, X.shape))
        return nz, f, inhalt

    def knotenflaechen(self, nummern):
        """Flächenanteil je Knoten (konsistente Verteilung einer Einheitslast; Summe = Inhalt). (Knoten, Anteile)."""
        nz, f, _ = self.knotenlasten_feld(nummern, lambda X, n, wJ: np.broadcast_to([1.0, 0.0, 0.0], X.shape))
        return nz, f[:, 0]

    def knoten_normalen(self, nummern):
        """Außennormale je Flächenknoten: Normale der Tri6 an der Knotenstelle, über die anliegenden Dreiecke gemittelt."""
        tri = self.tri6(nummern)
        Xk = self.knoten[tri]
        vz = np.sign(np.einsum("ij,ij->i", np.cross(Xk[:, 1] - Xk[:, 0], Xk[:, 2] - Xk[:, 0]),
                               self.dreiecke_normalen(nummern)))
        summe = np.zeros((len(self.knoten), 3))
        for j, (r, s) in enumerate(_TRI6_RS):
            _, dNr, dNs = _tri6_form(r, s)
            c = np.cross(np.einsum("k,ikj->ij", dNr, Xk), np.einsum("k,ikj->ij", dNs, Xk))
            np.add.at(summe, tri[:, j], vz[:, None] * c / np.linalg.norm(c, axis=1)[:, None])
        k = np.unique(tri)
        n = summe[k]
        return k, n / np.linalg.norm(n, axis=1)[:, None]

    def zylinder(self, nummern):
        """Achse einer Zylinderfläche aus dem Netz: (Punkt auf der Achse, Achsrichtung, Radius, Streuung des Radius)."""
        k, n = self.knoten_normalen(nummern)
        w, v = np.linalg.eigh(n.T @ n)
        ax = v[:, 0]
        p = self.knoten[k]
        e1 = np.cross(ax, np.eye(3)[int(np.argmin(np.abs(ax)))])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(ax, e1)
        u, w_ = p @ e1, p @ e2
        M = np.column_stack([u, w_, np.ones_like(u)])
        a, b, c = np.linalg.lstsq(M, u * u + w_ * w_, rcond=None)[0]
        u0, w0 = a / 2, b / 2
        r = np.sqrt(max(c + u0 * u0 + w0 * w0, 0.0))
        x0 = u0 * e1 + w0 * e2 + ax * float((p @ ax).mean())
        rr = np.hypot(u - u0, w_ - w0)
        # LG1/L3: Abweichung wie Rapid (Radiusstreuung und Normalen zur Achse, Grenze bc_arten.ZYLINDER_STREUUNG_MAX); bis
        # v5.3.43 (größter − kleinster Radius)/Radius mit Grenze 1 %
        return x0, ax, float(r), zylinder_abweichung(p, n, x0, ax)[0]

    def tri6_seiten(self, el, seite):
        """Tri6 (Ecken, dann Kanten ab, bc, ca) der Elementseiten (Element 0-basiert, Seite 1–4)."""
        mitte = {(0, 1): 4, (1, 2): 5, (2, 0): 6, (0, 3): 7, (1, 3): 8, (2, 3): 9}
        mitte.update({(b, a): m for (a, b), m in list(mitte.items())})
        lokal = np.array([[*e, mitte[(e[0], e[1])], mitte[(e[1], e[2])], mitte[(e[2], e[0])]] for e in SEITEN_ECKEN])
        return self.tets[np.asarray(el)[:, None], lokal[np.asarray(seite) - 1]]

    def druck_kraefte(self, el, seite, p):
        """Knotenkräfte (n, 3) eines Drucks p je Elementseite (positiv auf die Fläche, −p·n nach außen), konsistent."""
        tri = self.tri6_seiten(el, seite)
        Xk = self.knoten[tri]
        c_el = self.knoten[self.tets[np.asarray(el), :4]].mean(axis=1)
        vz = np.sign(np.einsum("ij,ij->i", Xk[:, :3].mean(axis=1) - c_el,
                               np.cross(Xk[:, 1] - Xk[:, 0], Xk[:, 2] - Xk[:, 0])))
        f = np.zeros((len(self.knoten), 3))
        for (r, s), w in zip(_GAUSS_RS, _GAUSS_W):
            N, dNr, dNs = _tri6_form(r, s)
            c = np.cross(np.einsum("k,ikj->ij", dNr, Xk), np.einsum("k,ikj->ij", dNs, Xk))   # Länge = J
            t = -(np.asarray(p, float) * vz)[:, None] * c * w
            np.add.at(f, tri, N[None, :, None] * t[:, None, :])
        return f

    def volumen_kraefte(self, b):
        """Knotenkräfte (n, 3) einer Volumenkraft b (N/mm³) je Element (m, 3), konsistent (4-Punkt-Gauß)."""
        from src.praezise.frd_lesen import _tet10_form
        a, c = 0.1381966011250105, 0.5854101966249685
        L = np.array([[c, a, a, a], [a, c, a, a], [a, a, c, a], [a, a, a, c]])
        N, dN = _tet10_form(L)
        X = self.knoten[self.tets]
        f = np.zeros((len(self.knoten), 3))
        for g in range(4):
            detJ = np.linalg.det(np.einsum("in,mnj->mij", dN[g], X))
            np.add.at(f, self.tets, (detJ / 24.0)[:, None, None] * N[g][None, :, None] * np.asarray(b)[:, None, :])
        return f

    def schwerpunkt(self, nummern):
        _, _, X, _, wJ = self.quadratur(nummern)
        return (wJ[..., None] * X).sum(axis=(0, 1)) / wJ.sum()


# ---------------------------------------------------------------------------------------------- Hilfen
def _zeilen(ids, je=16):
    ids = [str(int(i)) for i in ids]
    return "\n".join(", ".join(ids[i:i + je]) for i in range(0, len(ids), je))


def _z(v):
    return f"{float(v):.10g}"


def _vec(v, was, std=None):
    if v is None:
        if std is None:
            raise AuftragFehler(f"{was} fehlt.")
        return np.asarray(std, float)
    a = np.asarray([float(str(c).replace(",", ".")) for c in v], float).ravel()
    if a.shape != (3,):
        raise AuftragFehler(f"{was}: drei Komponenten nötig.")
    return a


def _kennlinie(k, name):
    k = np.asarray(k, float)
    if k.ndim != 2 or k.shape[1] != 2 or len(k) < 1 or k[0, 1] != 0.0 or np.any(np.diff(k[:, 1]) <= 0):
        raise AuftragFehler(f"Werkstoff „{name}“: Kennlinie [[σ, ε_pl], …] mit ε_pl = 0 am Anfang und "
                            "steigender plastischer Dehnung nötig.")
    return k


def kennlinien_raster(kurven, name="Werkstoff"):
    """Kennlinien mehrerer Temperaturen auf ein gemeinsames ε_pl-Raster (Vereinigung aller Stützstellen); hinter dem
    letzten Punkt einer Kurve ideal-plastisch (Spannung konstant, wie CalculiX hinter dem Kurvenende). So interpoliert
    CalculiX zwischen den Temperaturen bei gleicher plastischer Dehnung – dieselbe Regel wie materials.datensatz."""
    ks = [_kennlinie(k, name) for k in kurven]
    raster = np.unique(np.concatenate([k[:, 1] for k in ks]))
    return [np.column_stack([np.interp(raster, k[:, 1], k[:, 0]), raster]) for k in ks]


# Hyperelastische Modelle (WD1-Namen, Doku 52 § 1) → CalculiX *HYPERELASTIC (PR5, Doku 51 § 8). Ogden: N = Zahl der
# MUi; Reihenfolge MU1, ALPHA1, MU2, ALPHA2, …, D1 … DN. Höchstens 8 Werte je Zeile.
HYPER_KARTEN = {"neo_hooke": ("NEO HOOKE", ("C10",), ("D1",)), "mooney_rivlin": ("MOONEY-RIVLIN", ("C10", "C01"), ("D1",)),
                "yeoh": ("YEOH", ("C10", "C20", "C30"), ("D1", "D2", "D3"))}
# Kompressionsmodul, wenn D1 fehlt oder 0 ist (gefüllte Gummimischungen, wie werkstoff_anpassung.K_STANDARD): CalculiX
# setzt bei D1 = 0 selbst ν = 0,475 – viel zu weich für eingespannten Gummi (Doku 51 § 1.5).
K_GUMMI = 2000.0
# D2, D3 … = 0 bedeutet „kein Term (J − 1)^(2i)/Di“; CalculiX setzt bei 0 aber eigene Werte ein (Meldung „default value
# was used for compressibility coefficients“, Doku 33 „PR5“). Ein sehr großes D schaltet den Term ab.
D_AUS = 1.0e10


def hyper_parameter(w):
    """(Karte, Parameternamen, Werte) des hyperelastischen Werkstoffs `w`; fehlendes oder verschwindendes D1 wird
    2/K_GUMMI, fehlende D2/D3 werden 0. Prüft μ0 > 0 (Anfangsschubmodul)."""
    p = {k: float(v) for k, v in (w.hyper_parameter or {}).items() if v not in (None, "")}
    if w.hyper_modell == "ogden":
        n = sum(1 for k in p if k.startswith("MU"))
        if not 1 <= n <= 3:              # EX1/E10: CalculiX kennt *HYPERELASTIC, OGDEN nur mit N = 1 … 3
            raise AuftragFehler(f"Werkstoff „{w.name}“ (Ogden): 1 bis 3 Terme MU1/ALPHA1 … nötig (angegeben {n}); "
                                "Kurve mit höchstens 3 Termen anpassen.")
        form = tuple(f"{k}{i}" for i in range(1, n + 1) for k in ("MU", "ALPHA"))
        dn = tuple(f"D{i}" for i in range(1, n + 1))
        karte, mu0 = f"OGDEN, N={n}", None
    elif w.hyper_modell in HYPER_KARTEN:
        karte, form, dn = HYPER_KARTEN[w.hyper_modell]
    else:
        raise AuftragFehler(f"Werkstoff „{w.name}“: hyperelastisches Modell „{w.hyper_modell}“ unbekannt.")
    fehlt = [k for k in form if k not in p]
    if fehlt:
        raise AuftragFehler(f"Werkstoff „{w.name}“ ({karte}): Parameter {', '.join(fehlt)} fehlen.")
    if w.hyper_modell == "ogden":
        if any(abs(p[f"ALPHA{i}"]) < 1e-12 for i in range(1, len(dn) + 1)):
            raise AuftragFehler(f"Werkstoff „{w.name}“ (Ogden): ALPHAi = 0 ist nicht erlaubt.")
        mu0 = sum(p[f"MU{i}"] for i in range(1, len(dn) + 1))
    else:
        mu0 = 2.0 * (p["C10"] + p.get("C01", 0.0))
    if not mu0 > 0:
        raise AuftragFehler(f"Werkstoff „{w.name}“: Anfangsschubmodul μ0 = {mu0:.4g} MPa ≤ 0 – Parameter prüfen "
                            "(Kurvenanpassung, Doku 52 § 4).")
    if not p.get("D1"):
        p["D1"] = 2.0 / K_GUMMI
    if any(p.get(k, 0.0) < 0 for k in dn):
        raise AuftragFehler(f"Werkstoff „{w.name}“: D-Parameter (Kompressibilität) dürfen nicht negativ sein.")
    for k in dn[1:]:                 # CalculiX ersetzt D2, D3 … = 0 durch eigene Werte (gemessen) – Term abschalten
        if not p.get(k):
            p[k] = D_AUS
    namen = form + dn
    return karte, namen, [p[k] for k in namen]


def hyper_karten(w):
    """Zeilen *HYPERELASTIC für einen hyperelastischen Werkstoff (höchstens 8 Werte je Zeile)."""
    karte, _, werte = hyper_parameter(w)
    z = [f"*HYPERELASTIC, {karte}"]
    for i in range(0, len(werte), 8):
        z.append(", ".join(_z(v) for v in werte[i:i + 8]))
    return z


def hat_gummi(auftrag):
    """Ein Bauteil ist hyperelastisch (Gummi rechnet immer mit großen Verformungen)."""
    return any(b.werkstoff.verhalten == "hyperelastisch" for b in auftrag.bauteile)


def werkstoff_karten(w, name):
    """*MATERIAL-Block eines Werkstoffs (auftrag.Werkstoff). Mit Datensätzen je Temperatur (WD1) werden *ELASTIC und
    *PLASTIC temperaturabhängig geschrieben (dritte Spalte T in °C); CalculiX wertet sie an der Knotentemperatur aus
    (Basistemperatur des Werkstoffs + ΔT des Lastfalls und Schritts, InpSchreiber)."""
    z = [f"*MATERIAL, NAME={name}"]
    saetze = w.datensaetze() if w.verhalten != "hyperelastisch" else []
    if saetze:
        z += ["*ELASTIC"] + [f"{_z(E)}, {_z(nu)}, {_z(T)}" for T, E, nu, _ in saetze]
        if w.verhalten == "elastisch_plastisch":
            if any(k is None for *_, k in saetze):
                raise AuftragFehler(f"Werkstoff „{w.name}“: Datensatz ohne Kennlinie (σ_Y/ε_Y oder Kennlinie angeben).")
            z.append("*PLASTIC" + (", HARDENING=KINEMATIC" if w.verfestigung == "kinematisch" else ""))
            for (T, *_), k in zip(saetze, kennlinien_raster([k for *_, k in saetze], w.name)):
                z += [f"{_z(s)}, {_z(e)}, {_z(T)}" for s, e in k]
        z += ["*DENSITY", _z(w.rho * 1e-9)]
        if w.alpha:
            z += ["*EXPANSION", _z(w.alpha)]
        return "\n".join(z)
    if w.verhalten == "hyperelastisch":
        z += hyper_karten(w)
    else:
        z += ["*ELASTIC", f"{_z(w.E)}, {_z(w.nu)}"]
        if w.verhalten == "elastisch_plastisch":
            k = _kennlinie(w.kennlinie, w.name)
            z.append("*PLASTIC" + (", HARDENING=KINEMATIC" if w.verfestigung == "kinematisch" else ""))
            z += [f"{_z(s)}, {_z(e)}" for s, e in k]
    z += ["*DENSITY", _z(w.rho * 1e-9)]                       # g/cm³ → t/mm³
    if w.alpha:
        z += ["*EXPANSION", _z(w.alpha)]
    return "\n".join(z)


def ist_nichtlinear(auftrag):
    """Newton-Schritte nötig: große Verformungen, nichtlinearer Werkstoff oder Kontakt mit Abheben/Gleiten."""
    return (auftrag.rechnung.grosse_verformung or any(b.werkstoff.verhalten != "linear" for b in auftrag.bauteile)
            or any(k.art != "bonded" for k in auftrag.kontakte))


def temperaturabhaengig(werkstoff):
    """Werkstoff mit Datensätzen je Temperatur (CalculiX braucht dann absolute Knotentemperaturen in °C)."""
    return werkstoff.verhalten != "hyperelastisch" and bool(werkstoff.temperatur_daten)


# Automatische Schrittweite (PR4, Doku 51 § 7): bei Divergenz bzw. zu langsamer Konvergenz das Inkrement halbieren
# (CalculiX-Standard: 0,25 bzw. 0,5), dafür bis zu 10 statt 5 Wiederholungen (gleiche kleinste Schrittweite 2⁻¹⁰ ≈ 4⁻⁵).
# Zeile 1: I_0, I_R, I_P, I_C, I_L, I_G, I_S, I_A (Wiederholungen); Zeile 2: D_f, D_C, D_B, D_A, D_S, D_H, D_D (Wachstum).
STEUERUNG_INKREMENTE = ("*CONTROLS, PARAMETERS=TIME INCREMENTATION\n4, 8, 9, 16, 10, 4, 0, 10\n"
                        "0.5, 0.5, 0.75, 0.85, 0., 0., 1.5")
FREQUENZ_SCHRITTENDE = 100000        # *NODE/EL FILE: nur das Ende jedes Schritts (CalculiX schreibt es immer)
# Vorschritt bei freien Bauteilen (PR6, Doku 51 § 10.5): 1 % der Last von Schritt 1 mit weichen Federn schließt den
# Kontakt; Schritt 1 rampt dann ohne Federn von 1 % auf die volle Last. Mit voller Last im Vorschritt trugen die Federn
# am Hertz-Fall 80 % der Last, nach dem Lösen sprang der Zustand (p₀ 23 100 statt 5 769 MPa, Doku 33 „PR6“).
VOR_ANTEIL = 0.01
# KT2: Bauteil nur über Kontakt gehalten (reibungsfrei hält quer nichts) – nach dem Vorschritt halten sehr weiche
# Federn (SPRING1 an denselben bis zu 200 Eckknoten, je Richtung k = STAB_FEDER·E·h, wie Rapid 1e-10·E·h je Knoten) die
# freien Richtungen in ALLEN Schritten; ohne sie trieb der obere Würfel ( reibungsfrei) um 238 mm seitlich weg.
# Ihre Kraft wird nach der Rechnung geprüft (rechnung.stabilisierung_hinweise, Grenze wie Rapid 0,1 % der Last).
STAB_FEDER = 1e-9
# EX1/R8: elastische Bettung nur in Flächennormale; in der Fläche schwache Stabilisierung (Anteil der Bettungsfeder)
FEDER_TANGENTIAL = 1e-6
# RP1: Messfeder der nachgiebigen Fernpunkte, k = FEDER_FERNPUNKT·E·L (Drehung ·L²): Federweg ≈ 1e-6 der Verformung
FEDER_FERNPUNKT = 1e6
# PK6: der Vorschritt (1 % der Last, nur zum Schließen des Kontakts) in einem Inkrement: Ergebnis bitgleich, 6 von 46 Iterationen
# weniger (P14, Doku 33 „PK6“). Start / – / größtes Inkrement.
VORSCHRITT_INKREMENT = (1.0, 1e-5, 1.0)
# PK5, Gummi im Kontakt (Doku 51 § 10.5b): nahezu inkompressibler Gummi (D1 = 0,001, K = 2 000 MPa) mit Kontakt divergiert in
# CalculiX bei Inkrementen über ≈ 0,08 der Schrittlast (O-Ring P20: Restkraft 10⁸ in der Dickenrichtung, auch nach Halbierung
# und am Schrittwechsel); Start 0,02 / größtes 0,05 rechnet ohne Wiederholung (Doku 33 „PK5“). Gilt für alle Schritte mit
# Standard-Inkrementen; eigene Angaben des Anwenders bleiben.
GUMMI_KONTAKT_INKREMENT = (0.02, 1e-5, 0.05)
# EX1/E6: plastischer Werkstoff im Kontakt → kleine Inkremente wie beim Gummi. Der Schnapphaken (Referenz, Fließbeginn 12,8 MPa)
# brach mit dem Kontakt-Standard (ein Inkrement je Schritt) nach Halbierungen 1 → 0,125 an der Nasenkante ab („too many
# cutbacks“ bei 12 % des Wegs); mit 0,02/0,05 lief er darüber hinaus (Doku 33 „EX1“). Mit Rapid-Vorlauf (großes Gleiten)
# folgt die Schrittweite dessen Teilschritten (1/Zahl der Teilschritte je Lastschritt, PLASTIK_KONTAKT_GRENZEN).
PLASTIK_KONTAKT_INKREMENT = (0.02, 1e-5, 0.05)
PLASTIK_KONTAKT_GRENZEN = (0.005, 0.05)
# EX6 (N198): gleitet eine fein vernetzte Kontaktrundung (netzsteuerung.kontakt_rundungen, Netz.kontakt_rundungen) über die
# Gegenseite, höchstens RUNDUNG_GLEITANTEIL·(Netzgröße der Gegenseite am Gleitstreifen) Weg je Inkrement – sonst springt der
# Kontakt über die feinen Elemente (Standard: ein Inkrement je Schritt, Haken-VM an der Kontaktstelle 1,2 statt 9,9 MPa).
# Schnapphaken 0,6·0,1 = 0,06 mm (V9 Doku 33 „EX6“: Kraftrichtung und Spannung an der Kontaktstelle richtig).
RUNDUNG_GLEITANTEIL = 0.6
# UK3, Kraft-Weg je Inkrement (Doku 51 § 7.1): ab Programmschritt 2 beginnt der Schritt gleich mit dem größten Inkrement
# (0,25 statt 0,1 → 4 statt 6 Inkremente je Schritt); der Anwender hat die Last schon fein gestuft. Nur Standardwerte:
# eigene Inkremente, Gummi, Vorschritt und Teilschritte nach einem Kontakt-Ereignis (Start t0 > 0) behalten ihre Werte.
# Bei Problemen halbiert ccx selbst (STEUERUNG_INKREMENTE).
VERLAUF_FOLGESTART = 0.25
FRONTAL_COS = 0.7071       # PK1, Rollentausch: Hauptseite = Dreiecke der Gegenseite höchstens 45° von entgegengesetzt


def stufenform(A, C):
    """Reduzierte Stufenform von [A | C] mit voller Pivotsuche über die Spalten von A (Zeilen a·u = C·w).
    Rückgabe: Liste (Pivotspalte, Zeile von A (3,), Zeile von C) – je Pivotspalte genau eine Zeile; Zeilen ohne Pivot,
    deren rechte Seite nicht 0 ist, als Liste `widerspruch`."""
    A, C = np.array(A, float), np.array(C, float)
    frei = list(range(A.shape[1]))
    zeilen = list(range(A.shape[0]))
    piv = []
    while zeilen and frei:
        sub = np.abs(A[np.ix_(zeilen, frei)])
        i, j = np.unravel_index(int(np.argmax(sub)), sub.shape)
        if sub[i, j] <= _NULL:
            break
        r, c = zeilen[i], frei[j]
        f = A[r, c]
        A[r] /= f
        C[r] /= f
        for q in range(A.shape[0]):
            if q != r and abs(A[q, c]) > 0.0:
                g = A[q, c]
                A[q] -= g * A[r]
                C[q] -= g * C[r]
        A[np.abs(A) <= _NULL] = 0.0
        piv.append((c, r))
        zeilen.remove(r)
        frei.remove(c)
    widerspruch = [q for q in zeilen if np.any(np.abs(C[q]) > _NULL)]
    return [(c, A[r].copy(), C[r].copy()) for c, r in sorted(piv)], widerspruch


# ---------------------------------------------------------------------------------------------- Schreiber
class InpSchreiber:
    def __init__(self, auftrag, netz):
        self.a, self.netz = auftrag, netz
        self.loeser = CL.loeser_fuer(auftrag.rechnung.loeser)   # CX1: PaStiX, wenn das Programm ihn hat, sonst SPOOLES
        self.n0 = len(netz.knoten)
        self._nsets = {}                                  # Name → Knoten (0-basiert)
        self._extra = []                                  # Hilfsknoten (Koordinaten), Nummern ab n0
        self._bed = {}                                    # Knoten → [(a (3,), Randbedingung-Index h, c)]
        self._werte = []                                  # h → (bc, Wert-Faktor) vorgegebener Werte w_h je Schritt
        self._federn = []                                 # (Name, Knoten, k je Knoten, Normale je Knoten)
        self._starr = []                                  # (Gruppe, ref, rot)
        self._starr_von = np.full(self.n0, -1, np.int64)  # UA6: Knoten → Index in _starr seines starren Bauteils, −1 = keins
        self._starr_bauteil = {}                          # UA6: Index in _starr → Bauteile (starre Bauteile)
        self._nachgiebig = []                             # RP1: Fernpunkt nachgiebig – Gleichungen Σ t_k·u − u_R = 0
        self.lager = []                                   # Lagerreaktionen: dict(schluessel, anzeige, art, knoten, bezug …)
        self._akt_lager = None                            # Index in `lager` während _lager die Zeilen anlegt
        self._knoten_lager = {}                           # Knoten → [(Lagerindex, Richtung)]
        self._lasten, self._n_schritte = [], 1
        self.verlauf = []                                 # Messstellen Kraft-Weg je Inkrement (_verlauf_gruppen)
        self.temperaturen = {}                            # Schritt → {Bauteil: °C} (nur Werkstoffe mit Temperaturdaten)
        self.temperaturen_bereich = {}                    # TM4: Schritt → {Bauteil: (kleinste, größte °C)} bei berechnetem Feld
        self.dt_ignoriert = False                         # TM4: ΔT je Bauteil neben dem berechneten Feld nicht angewendet
        self.waerme_dt = None                             # TM4: berechnetes Temperaturfeld {Schritt k: ΔT je Knoten (n0,)} (K)
        self.waerme_bezug = 23.0                          # TM4: Bezugstemperatur des Feldes (°C) = Anfangstemperatur
        self.hinweise = []
        # PK1, Kontakt nach wahrem Abstand (von rechnung.rechne nach einem Befund der Spaltprüfung gesetzt):
        # {"je_flaeche": {Paarindex, …}, "ereignisse": [(Schritt k, Anteil τ, Paarindex, Hauptfläche, "REMOVE"/"ADD")]}
        self.kontakt_ablauf = {}
        self.haupt_flaechen = {}                          # Paarindex → [(Hauptfläche oder None, Flächenname KH…)]
        self.teilschritte = []                            # je ccx-Schritt (Schritt k, τ0, τ1, Vorschritt)
        self.steuerung = []                               # je ccx-Schritt (Start, größtes Inkrement), UK1
        self._aus = set()                                # abgeschaltete Flächennamen KH… (kein *CONTACT PRINT)
        self.umgekehrt = {}                               # (Paar, Fläche) → (Nebenseite KU…, Hauptseite KG…), PK1

    # ------------------------------------------------------------------ Gruppen und Hilfsknoten
    def _nset(self, name, knoten):
        if name not in self._nsets:
            self._nsets[name] = np.unique(np.asarray(knoten, dtype=np.int64))
        return name

    def _flaechen_nset(self, nummern):
        name = "F" + "_".join(map(str, sorted(nummern)))
        return self._nset(name, self.netz.knoten_von(nummern))

    def _hilfsknoten(self, xyz):
        self._extra.append(np.asarray(xyz, float))
        return self.n0 + len(self._extra) - 1

    def _wert_index(self, bc, faktor=1.0):
        """Vorgegebener Wert w_h einer Randbedingung (Faktor je Schritt aus bc); Rückgabe h."""
        self._werte.append((bc, float(faktor)))
        return len(self._werte) - 1

    def _bedingung(self, knoten, richtungen, h=None, c=None):
        """Zeilen a·u = c·w_h je Knoten (richtungen (k,3) bzw. (3,), c je Knoten oder Zahl). Während eines Lagers
        (`_akt_lager`) wird die Richtung für die Aufteilung der Reaktionskräfte vermerkt."""
        knoten = np.atleast_1d(knoten)
        R = np.broadcast_to(np.asarray(richtungen, float), (len(knoten), 3))
        cc = np.broadcast_to(np.asarray(0.0 if c is None else c, float), (len(knoten),))
        for k, r, w in zip(knoten, R, cc):
            self._bed.setdefault(int(k), []).append((r.copy(), h, float(w)))
            if self._akt_lager is not None:
                self._knoten_lager.setdefault(int(k), []).append((self._akt_lager, r.copy()))

    def reaktions_aufteilung(self):
        """Für die Lagerreaktionen: Knoten mit Lagerrichtungen (Knoten (k,), Richtungen (k, m, 3), Lager (k, m), −1 =
        leer). Die Reaktionskraft eines Knotens wird auf die Lager verteilt, deren Richtungen sie aufnehmen (kleinste
        Norm) – an der Kante zweier Lager bekommt jedes nur seinen Anteil."""
        kn = np.array(sorted(k for k in self._knoten_lager if k < self.n0), dtype=np.int64)   # ohne Hilfsknoten (Gelenk)
        m = max((len(self._knoten_lager[int(k)]) for k in kn), default=0)
        R = np.zeros((len(kn), m, 3))
        L = np.full((len(kn), m), -1, dtype=np.int64)
        for i, k in enumerate(kn):
            for j, (li, r) in enumerate(self._knoten_lager[int(k)]):
                R[i, j], L[i, j] = r, li
        return kn, R, L

    # ------------------------------------------------------------------ Lager und Verschiebungen
    def _lager(self, r, bc):
        n_vor = len(self.lager)
        self._akt_lager = n_vor
        try:
            self._lager_zeilen(r, bc)
        finally:
            self._akt_lager = None
        i = self._starr_index(r.flaechen)
        if i is not None and len(self.lager) > n_vor and "federn" not in self.lager[-1]:
            # UA6: Lager auf einem starren Bauteil – Reaktion = Kraft am Bezugs-/Drehknoten (.dat) abzüglich der Lasten
            # auf dem Bauteil (rechnung.lagerreaktionen, wie Gelenk); mehrere Lager desselben Bauteils teilen sie sich
            L = self.lager[-1]
            L.update(knoten=np.array([self._starr[i][1]]), dat_kraft=f"RB{i}", dat_moment=f"RD{i}")
            namen = [x["anzeige"] for x in self.lager if x.get("dat_kraft") == f"RB{i}"]
            if len(namen) > 1:
                self.hinweise = [h for h in self.hinweise if not h.startswith(f"Lager auf dem starren Körper ST{i}")]
                self.hinweise.append(f"Lager auf dem starren Körper ST{i} ({', '.join(namen)}): die Lagerreaktion gilt "
                                     "für alle zusammen (jedes dieser Lager zeigt die Summe).")

    def _starr_index(self, flaechen):
        """UA6: Index in _starr, wenn alle Knoten der Flächen zu demselben starren Bauteil gehören, sonst None."""
        if not flaechen or not self._starr_bauteil:
            return None
        i = np.unique(self._starr_von[self.netz.knoten_von(flaechen)])
        return int(i[0]) if len(i) == 1 and i[0] >= 0 else None

    def _starre_bauteile(self):
        """UA6 (U25): je Gruppe starrer Bauteile (untereinander über Verbund verbunden) ein *RIGID BODY über alle Knoten;
        Bezugs- und Drehknoten im Schwerpunkt der Knoten. Ein verbundenes verformbares Bauteil hängt an den gemeinsamen
        Knoten. Lasten auf den Flächen gibt CalculiX über die Kopplung an den Bezugsknoten weiter."""
        a, netz = self.a, self.netz
        starr = [b.index for b in a.bauteile if b.werkstoff.starr]
        if not starr or self._starr_bauteil:
            return
        eltern = {t: t for t in starr}

        def wurzel(i):
            while eltern[i] != i:
                i = eltern[i]
            return i
        for k in a.kontakte:
            if k.art == "bonded" and k.bauteil_a in eltern and k.bauteil_b in eltern:
                eltern[wurzel(k.bauteil_a)] = wurzel(k.bauteil_b)
        for g in sorted({wurzel(t) for t in starr}):
            teile = [t for t in starr if wurzel(t) == g]
            kn = np.unique(netz.tets[np.isin(netz.tet_teil, teile)])
            if not len(kn):
                continue
            if np.any(self._starr_von[kn] >= 0):
                raise NichtUebersetzt("Zwei starre Bauteile teilen Knoten ohne Verbund – bitte Kontakt „Verbund“ setzen.")
            xr = netz.knoten[kn].mean(axis=0)
            ref, rot = self._hilfsknoten(xr), self._hilfsknoten(xr)
            i = len(self._starr)
            self._nset(f"ST{i}", kn)
            self._nset(f"RB{i}", [ref])
            self._nset(f"RD{i}", [rot])
            self._starr.append((f"ST{i}", ref, rot))
            self._starr_von[kn] = i
            self._starr_bauteil[i] = teile
            namen = ", ".join(f"„{a.bauteile[t].name}“" for t in teile)
            self.hinweise.append(f"{namen}: starrer Körper – verformt sich nicht (Spannungen dort nicht gerechnet, grau dargestellt); Lager auf seinen "
                                 "Flächen halten ihn als Ganzes.")
        starre = {t for v in self._starr_bauteil.values() for t in v}
        for s in a.schrauben:
            if s.aktiv and s.bauteil is not None and int(s.bauteil) in starre:
                raise NichtUebersetzt(f"„{s.anzeige or 'Schraubenvorspannung'}“: die Schraube ist ein starres Bauteil – "
                                      "Vorspannung braucht eine verformbare Schraube (Werkstoff ohne „Starrer Körper“).")

    def _lager_zeilen(self, r, bc):
        art = Art(r.art)
        netz = self.netz
        if art in (Art.GELENK_PUNKT, Art.GELENK_ACHSE):
            # LG1: EIN Rechenweg – Gelenk Punkt/Achse als Fernpunkt (bc_arten.migriere: u gesperrt, Drehungen
            # frei bzw. nur Drehung 1 um die Achse); bis v5.3.43 eigener Zweig (Achse: Drehungen quer zur Achse gesperrt)
            bc, art = migriere(bc), Art.FERNPUNKT
        if art == Art.FERNPUNKT and bc.get("rp_kopplung") == "nachgiebig":
            self._fernpunkt_nachgiebig(r, bc)
            return
        if art == Art.FERNPUNKT:
            g = self._flaechen_nset(r.flaechen)
            A, xr0 = self._fernpunkt_achsen(r, bc)
            ref, rot, xr, _ax = self._starrer_koerper(r, bc, g, xr0)
            # RP1: je Freiheitsgrad des Bezugspunkts gesperrt (Wert, Standard 0) oder frei – Verschiebungen am
            # Bezugsknoten, Drehungen am Drehknoten des *RIGID BODY (Freiheitsgrade 1–3 = Drehwinkel in rad); LG1: entlang
            # der Richtungen des Fernpunkts (rp_achsen), alle drei gesperrt → Modellachsen (dieselbe Bedingung, *BOUNDARY)
            try:
                gesperrt, wert = fernpunkt_sperre(bc)
            except ValueError as e:
                raise AuftragFehler(str(e)) from None
            h = self._wert_index(bc) if any(wert) else None
            for knoten_, sl in ((ref, slice(0, 3)), (rot, slice(3, 6))):
                for d, c in self._fernpunkt_richtungen(A, gesperrt[sl], wert[sl]):
                    self._bedingung(knoten_, d, h, c if h is not None else None)
            i = len(self._starr) - 1
            self.lager.append(dict(schluessel=r.schluessel, anzeige=r.anzeige, art=r.art, knoten=np.array([ref]),
                                   bezug=xr, dat_kraft=f"RB{i}", dat_moment=f"RD{i}"))
            return
        knoten = netz.knoten_von(r.flaechen)
        self._flaechen_nset(r.flaechen)
        if art in LAGER_FEST:
            self._bedingung(knoten, np.eye(3)[0])
            self._bedingung(knoten, np.eye(3)[1])
            self._bedingung(knoten, np.eye(3)[2])
        elif art == Art.GLEITEND:
            for n in r.flaechen:
                nv = netz.ebene_normale([n])
                if nv is not None:
                    self._bedingung(netz.knoten_von([n]), nv)
                else:
                    k, nn = netz.knoten_normalen([n])
                    self._bedingung(k, nn)
        elif art == Art.ZYLINDER:
            x0, ax, rad, streu = netz.zylinder(r.flaechen)
            if streu > ZYLINDER_STREUUNG_MAX:
                self.hinweise.append(f"„{r.anzeige}“: Zylinderlager auf einer Fläche, die kein Zylinder ist (Radius streut "
                                     f"{100 * streu:.0f} %) – radial/tangential sind dort nicht eindeutig.")
            lock = bc.get("cyl_lock")
            lock = ("radial", "axial") if lock is None else tuple(lock)
            d = netz.knoten[knoten] - x0
            er = d - np.outer(d @ ax, ax)
            er /= np.maximum(np.linalg.norm(er, axis=1, keepdims=True), 1e-30)
            richt = {"radial": er, "tangential": np.cross(ax[None, :], er), "axial": np.tile(ax, (len(er), 1))}
            for k_ in ("radial", "tangential", "axial"):
                if k_ in lock:
                    self._bedingung(knoten, richt[k_])
        elif art == Art.ELASTISCH:
            c_bed = float(bc.get("bedding") or 0.0)
            if c_bed <= 0.0:
                raise AuftragFehler(f"„{r.anzeige}“: elastisch gebettetes Lager ohne Bettungsziffer (N/mm³ > 0).")
            kn, a = netz.knotenflaechen(r.flaechen)
            sel = a > 1e-12 * a.max()                           # Ecken ebener Tri6 tragen 0 (Rundung ±1e-17)
            # EX1/R8 (Entscheid des Nutzers 04.11.2026, wie RK1 in Rapid): Bettung nur in Flächennormale; tangential
            # nur schwache Stabilisierung (FEDER_TANGENTIAL · k), sonst wäre ein nur gebettetes Bauteil frei verschieblich
            kn_n, nrm = netz.knoten_normalen(r.flaechen)
            nrm = nrm[np.searchsorted(kn_n, kn[sel])]
            self._federn.append((f"B{len(self._federn)}", kn[sel], c_bed * a[sel], nrm))
            bezug = netz.schwerpunkt(r.flaechen)
            self.lager.append(dict(schluessel=r.schluessel, anzeige=r.anzeige, art=r.art, knoten=kn[sel],
                                   federn=c_bed * a[sel], normalen=nrm, bezug=bezug))
            h = (f"„{r.anzeige}“: die elastische Bettung wirkt nur senkrecht zur Fläche; in der Fläche hält sie nur "
                 "schwach (Stabilisierung) – seitliche Lasten über ein Lager abstützen.")
            if h not in self.hinweise:
                self.hinweise.append(h)
            return
        else:
            raise NichtUebersetzt(self._text_spaeter(r))
        self.lager.append(dict(schluessel=r.schluessel, anzeige=r.anzeige, art=r.art, knoten=knoten,
                               bezug=netz.schwerpunkt(r.flaechen)))

    def _verschiebung(self, r, bc):
        art = Art(r.art)
        netz = self.netz
        knoten = netz.knoten_von(r.flaechen)
        self._flaechen_nset(r.flaechen)
        if art == Art.VERSCHIEBUNG_VEKTOR:
            h = self._wert_index(bc)
            for d, c in enumerate(bc["value"]):
                if c is not None:
                    self._bedingung(knoten, np.eye(3)[d], h, float(c))
        elif art == Art.VERSCHIEBUNG_NORMAL:
            h = self._wert_index(bc)
            w = float(bc["value"])                       # positiv = in das Bauteil hinein: n·u = −w
            for n in r.flaechen:
                nv = netz.ebene_normale([n])
                if nv is not None:
                    self._bedingung(netz.knoten_von([n]), nv, h, -w)
                else:
                    k, nn = netz.knoten_normalen([n])
                    self._bedingung(k, nn, h, -w)
        else:
            raise NichtUebersetzt(self._text_spaeter(r))

    def _fernpunkt_nachgiebig(self, r, bc):
        """RP1 Fernpunkt nachgiebig (RBE3-artig, wie Rapid): je gesperrter Richtung k eine Gleichung Σ t_k·u − u_R = 0 über
        alle Flächenknoten (t_k = Knotenkräfte einer Einheitskraft bzw. eines Einheitsmoments am Punkt, statisch gleichwertig
        verteilt wie die Remote-Kraft) mit einem Hilfsknoten R (Freiheitsgrad 1 = mittlere Bewegung der Fläche in Richtung k,
        dort *BOUNDARY = Wert × Faktor). Die Reaktion an R ist die Kopplungskraft λ_k (.dat, Satz RBN<i>_<k>).
        Gemessen (Doku 33 RP1): *COUPLING/*DISTRIBUTING von CalculiX 2.23 hält mit Drehungen nichts (7e11 mm) – daher eigene
        Gleichungen."""
        try:
            gesperrt, wert = fernpunkt_sperre(bc)
        except ValueError as e:
            raise AuftragFehler(str(e)) from None
        netz = self.netz
        self._flaechen_nset(r.flaechen)
        A, xr0 = self._fernpunkt_achsen(r, bc)                # LG1: eigenes Achsensystem (rp_achsen)
        xr = bc.get("hinge_point")
        if xr is None:
            xr = netz.schwerpunkt(r.flaechen) if xr0 is None else xr0
        else:
            xr = _vec(xr, f"„{r.anzeige}“: Fernpunkt")
        xr = np.asarray(xr, float)
        h = self._wert_index(bc) if any(wert) else None
        i = len(self._nachgiebig)
        saetze = []
        E_max = max(float(b.werkstoff.E or 0.0) for b in self.a.bauteile) or 210000.0
        for k in range(6):
            if not gesperrt[k]:
                continue
            F = A[k] if k < 3 else np.zeros(3)
            M = A[k - 3] if k >= 3 else np.zeros(3)
            kn, kr, A_ = netz.knotenlasten_feld(r.flaechen, self._moment_feld(M, F, xr))[:3]
            terme = [(int(n), d, float(kr[j, d])) for j, n in enumerate(kn) for d in range(3) if abs(kr[j, d]) > 1e-14]
            # Kopplungskraft messen: Feder sehr hoher Steifigkeit zwischen R und einem festen Knoten G (G in keiner
            # Gleichung → Reaktion an G unverfälscht; RF an R selbst enthält die Umverteilung der Gleichungen, Doku 33 RP1).
            # Nachgiebigkeit 1/k ≈ 1e-6 der Bauteilsteifigkeit E·L (Drehung: k·L²)
            Lc = max(float(np.sqrt(max(float(np.sum(A_)), 1e-12))), 1e-6)
            k_pen = FEDER_FERNPUNKT * E_max * Lc * (Lc * Lc if k >= 3 else 1.0)
            R, G_ = self._hilfsknoten(xr), self._hilfsknoten(xr)
            name = f"RBN{i}_{k}"
            self._nset(name, [G_])
            self._nachgiebig.append(dict(terme=terme, R=R, G=G_, k=k_pen, h=h, c=float(wert[k]), name=name))
            saetze.append((name, k))
        self.lager.append(dict(schluessel=r.schluessel, anzeige=r.anzeige, art=r.art,
                               knoten=np.array([s["G"] for s in self._nachgiebig[-len(saetze):]]) if saetze else np.zeros(0, int),
                               bezug=xr, dat_rbn=saetze))

    def _zwang_nachgiebig(self, rand, gl):
        """RP1: Gleichungen der nachgiebigen Fernpunkte (Σ t_k·u − u_R = Wert·w_h) gemeinsam in die reduzierte Stufenform
        (`stufenform`, volle Pivotsuche über die freien Flächen-Freiheitsgrade): je Gleichung genau ein abhängiger
        Freiheitsgrad, der in keiner anderen Gleichung vorkommt – keine Kaskaden. Gemessen (Doku 33 RP1): mit einzeln
        gewählten abhängigen Freiheitsgraden (größter Faktor je Gleichung) war die Lösung bei sechs gesperrten Richtungen und
        einem Punkt 50 mm neben der Fläche unbrauchbar (Reaktion 1e5 statt 1 000 N, Spannung 366 statt 145 MPa)."""
        if not self._nachgiebig:
            return
        belegt = set(self._bed) | {k for k, _d, _a, _r in gl}
        for e in self._nachgiebig:
            belegt.discard(e["R"])
        alle = sorted({(n, d) for e in self._nachgiebig for n, d, _c in e["terme"]})
        kand = [t_ for t_ in alle if t_[0] not in belegt]
        fest = [t_ for t_ in alle if t_[0] in belegt]
        hs = sorted({e["h"] for e in self._nachgiebig if e["h"] is not None and e["c"] != 0.0})
        ik = {t_: j for j, t_ in enumerate(kand)}
        iff = {t_: j for j, t_ in enumerate(fest)}
        m = len(self._nachgiebig)
        A = np.zeros((m, len(kand)))
        X = np.zeros((m, len(fest) + m + len(hs)))      # übrige Terme links: feste Knoten, u_R, Wert·w_h
        for i, e in enumerate(self._nachgiebig):
            for n, d, c in e["terme"]:
                if (n, d) in ik:
                    A[i, ik[(n, d)]] = c
                else:
                    X[i, iff[(n, d)]] = c
            X[i, len(fest) + i] = -1.0
            if e["h"] is not None and e["c"] != 0.0:
                X[i, len(fest) + m + hs.index(e["h"])] = -e["c"]
        zeilen, _wid = stufenform(A, X)
        if len(zeilen) < m:
            raise NichtUebersetzt("Fernpunkt nachgiebig: die Kopplungsgleichungen sind auf dieser Fläche nicht unabhängig "
                                  "(zu wenige freie Knoten). Starre Kopplung wählen oder die Fläche vergrößern.")
        for c_, a_, x_ in zeilen:
            n, d = kand[c_]
            andere = [(kand[j][0], kand[j][1], float(a_[j])) for j in np.nonzero(a_)[0] if j != c_]
            andere += [(fest[j][0], fest[j][1], float(x_[j])) for j in np.nonzero(x_[:len(fest)])[0]]
            andere += [(self._nachgiebig[j]["R"], 0, float(x_[len(fest) + j])) for j in range(m)
                       if abs(x_[len(fest) + j]) > _NULL]
            rechts = {h: -float(x_[len(fest) + m + j]) for j, h in enumerate(hs) if abs(x_[len(fest) + m + j]) > _NULL}
            gl.append((n, d + 1, andere, rechts))
        for e in self._nachgiebig:                        # u_R = Federweg (≈ 0), G fest; unbenutzte Richtungen festhalten
            rand.append((e["G"], 1, {}))
            for dd in (2, 3):
                rand.append((e["R"], dd, {}))
                rand.append((e["G"], dd, {}))

    def _fernpunkt_achsen(self, r, bc):
        """LG1: Achsensystem des Fernpunkts (3×3, Zeilen = Richtungen 1–3, Modellsystem) und – bei Achse aus der Zylinderfläche
        (rp_achse_aus) – der Achspunkt als Bezugspunkt (sonst None). Keine Zylinderfläche → Abbruch „Achse angeben“ (gleiche
        Grenze und Meldung wie Rapid)."""
        if bc.get("rp_achse_aus") == ACHSE_AUS_ZYLINDER and bc.get("rp_achsen") is None:
            x0, ax, _, streu = self.netz.zylinder(r.flaechen)
            if streu > ZYLINDER_STREUUNG_MAX:
                raise AuftragFehler(achse_fehlt_text(r.anzeige or r.art))
            return achsen_aus_richtung(ax, 0), np.asarray(x0, float)
        try:
            return fernpunkt_achsen(bc), None
        except ValueError as e:
            raise AuftragFehler(str(e)) from None

    @staticmethod
    def _fernpunkt_richtungen(A, gesperrt, wert):
        """Bedingungen (Richtung, Wert) für drei Freiheitsgrade (Verschiebung oder Drehung) entlang der Zeilen von A. Sind alle
        drei gesperrt, dieselbe Sperre entlang der Modellachsen (Wert = Aᵀ·w): *BOUNDARY statt *EQUATION."""
        if all(gesperrt):
            v = np.asarray(A, float).T @ np.asarray(wert, float)
            return [(np.eye(3)[d], float(v[d])) for d in range(3)]
        return [(np.asarray(A[i], float), float(wert[i])) for i in range(3) if gesperrt[i]]

    def _starrer_koerper(self, r, bc, gruppe, xr0=None):
        """*RIGID BODY der Fläche: Bezugsknoten (Translation) und Drehknoten. Rückgabe (ref, rot, X_r, None). Bezugspunkt:
        Starre Kopplung/Fernpunkt-Last starr remote_point; Fernpunkt/Gelenk hinge_point, sonst xr0 (Achspunkt der
        Zylinderfläche), sonst Flächenschwerpunkt."""
        art = rechenart(bc, r.art)
        netz = self.netz
        ax = None
        if art == Art.STARRE_KOPPLUNG:
            xr = _vec(bc.get("remote_point"), f"„{r.anzeige}“: Referenzpunkt", [0.0, 0.0, 0.0])
        else:
            xr = bc.get("hinge_point")
            if xr is None and xr0 is not None:
                xr = xr0
            xr = netz.schwerpunkt(r.flaechen) if xr is None else _vec(xr, f"„{r.anzeige}“: Gelenkpunkt")
        if self._starr_bauteil and np.any(self._starr_von[self._nsets[gruppe]] >= 0):
            raise NichtUebersetzt(f"„{r.anzeige or r.art}“ liegt auf einem starren Bauteil – dort braucht es kein Gelenk und "
                                  "keine starre Kopplung.\nAbhilfe: Lager bzw. Kraft direkt auf die Fläche setzen (das starre "
                                  "Bauteil bewegt sich als Ganzes) oder den Werkstoff ohne „Starrer Körper“ wählen.")
        ref = self._hilfsknoten(xr)
        rot = self._hilfsknoten(xr)
        i = len(self._starr)
        self._nset(f"RB{i}", [ref])                     # einzelne Knoten: Reaktion aus der .dat (ccx schreibt Hilfsknoten
        self._nset(f"RD{i}", [rot])                     # ohne Element nicht in die .frd)
        self._starr.append((gruppe, ref, rot))
        return ref, rot, np.asarray(xr, float), ax

    # ------------------------------------------------------------------ Lasten
    def _last(self, r, bc):
        """Lastanteil einer Randbedingung (Wert im Lastfall): ("cload", {(knoten, dof): F}) oder
        ("dload", {(element, seite): p}) oder ("grav", (Betrag, Richtung))."""
        art = rechenart(bc, r.art)          # LG1: Fernpunkt-Last starr → Starre Kopplung, nachgiebig → Remote-Kraft
        netz = self.netz
        wert = bc.get("value")
        if art == Art.DRUCK:
            el, s = netz.elementseiten(r.flaechen)
            return "dload", {(int(e), int(k)): float(wert) for e, k in zip(el, s)}
        if art == Art.KRAFT_VEKTOR:
            return "cload", self._cload(*netz.knotenlasten(r.flaechen, _vec(wert, f"„{r.anzeige}“: Kraft"))[:2])
        if art == Art.KRAFT_NORMAL:
            nv = netz.ebene_normale(r.flaechen)
            if nv is not None and not self.a.rechnung.grosse_verformung:
                return "cload", self._cload(*netz.knotenlasten(r.flaechen, -float(wert) * nv)[:2])
            # gekrümmt: Druck F/A wie Rapid-Modus; bei großen Verformungen auch eben als Druck – folgt der Fläche (PR4)
            A = float(netz.quadratur(r.flaechen)[4].sum())
            el, s = netz.elementseiten(r.flaechen)
            return "dload", {(int(e), int(k)): float(wert) / A for e, k in zip(el, s)}
        if art == Art.SCHWERKRAFT:
            g = np.asarray(wert, float) * 1000.0                 # m/s² → mm/s²
            b = float(np.linalg.norm(g))
            return "grav", (b, g / b if b else np.zeros(3))
        if art == Art.MOMENT:
            M = _vec(wert, f"„{r.anzeige}“: Momentvektor") * 1000.0          # Nm → N·mm
            return "cload", self._cload(*netz.knotenlasten_feld(r.flaechen, self._moment_feld(M, np.zeros(3), None))[:2])
        if art == Art.FERNLAST:
            F = _vec(wert, f"„{r.anzeige}“: Kraftvektor", [0.0, 0.0, 0.0])
            xr = _vec(bc.get("remote_point"), f"„{r.anzeige}“: Referenzpunkt", [0.0, 0.0, 0.0])
            M = _vec(bc.get("remote_moment"), f"„{r.anzeige}“: Momentvektor", [0.0, 0.0, 0.0]) * 1000.0
            return "cload", self._cload(*netz.knotenlasten_feld(r.flaechen, self._moment_feld(M, F, xr))[:2])
        if art == Art.LAGERLAST:
            F = _vec(wert, f"„{r.anzeige}“: Kraftvektor")
            _, ax, _, streu = netz.zylinder(r.flaechen)
            if streu > ZYLINDER_STREUUNG_MAX:
                self.hinweise.append(f"„{r.anzeige}“: Lagerlast auf einer Fläche, die kein Zylinder ist (Radius streut "
                                     f"{100 * streu:.0f} %).")
            F_ax = float(F @ ax) * ax
            Fp = F - F_ax
            Fn = float(np.linalg.norm(Fp))
            Fh = Fp / Fn if Fn > 0 else np.zeros(3)

            def lager(X, n, wJ):
                c = np.clip(-(n @ Fh), 0.0, None)                    # cos θ auf der belasteten Hälfte
                s = Fn / max(float((wJ * c * c).sum()), 1e-30)
                return -(s * c)[..., None] * n + (F_ax / wJ.sum())[None, None, :]
            return "cload", self._cload(*netz.knotenlasten_feld(r.flaechen, lager)[:2])
        if art in (Art.PUNKTLAST, Art.KANTENLAST):
            F = _vec(wert, f"„{r.anzeige}“: Kraftvektor")
            stelle = bc.get("load_point" if art == Art.PUNKTLAST else "load_edge")
            if stelle is None:
                raise AuftragFehler(f"„{r.anzeige}“: Laststelle fehlt (Punkt bzw. Kante).")
            P = np.asarray(stelle, float).reshape(-1, 3)
            tri = netz.tri6(r.flaechen)
            p = netz.knoten[tri[:, :3]]
            h = float(np.median(np.linalg.norm(p[:, 1] - p[:, 0], axis=1)))
            R = 2.5 * h                                            # wie 2,5 Voxel im Rapid-Modus, hier 2,5 Elementkanten
            self.hinweise.append(f"„{r.anzeige}“: verteilt im Umkreis {R:.3g} mm (2,5 Elementkanten; Rapid-Modus: "
                                 "2,5 Voxel).")

            def abstand(X):
                Xf = X.reshape(-1, 3)
                if len(P) == 1:
                    return np.linalg.norm(Xf - P[0], axis=1).reshape(X.shape[:-1])
                d = np.full(len(Xf), np.inf)
                for a_, b_ in zip(P[:-1], P[1:]):
                    ab = b_ - a_
                    t = np.clip(((Xf - a_) @ ab) / max(float(ab @ ab), 1e-30), 0.0, 1.0)
                    d = np.minimum(d, np.linalg.norm(Xf - a_ - t[:, None] * ab, axis=1))
                return d.reshape(X.shape[:-1])

            def punkt(X, n, wJ):
                w = (abstand(X) <= R).astype(float)
                A = float((w * wJ).sum())
                if A <= 0:
                    raise AuftragFehler(f"„{r.anzeige}“: Punkt bzw. Kante liegt nicht auf der gewählten Fläche.")
                return (w / A)[..., None] * F[None, None, :]
            return "cload", self._cload(*netz.knotenlasten_feld(r.flaechen, punkt)[:2])
        if art == Art.STARRE_KOPPLUNG:
            g = self._flaechen_nset(r.flaechen)
            ref, rot, xr, _ = self._starrer_koerper(r, bc, g)
            F = _vec(wert, f"„{r.anzeige}“: Kraftvektor", [0.0, 0.0, 0.0])
            M = _vec(bc.get("remote_moment"), f"„{r.anzeige}“: Momentvektor", [0.0, 0.0, 0.0]) * 1000.0
            daten = {(ref, d + 1): float(F[d]) for d in range(3) if F[d] != 0.0}
            daten.update({(rot, d + 1): float(M[d]) for d in range(3) if M[d] != 0.0})
            return "cload", daten
        raise NichtUebersetzt(self._text_spaeter(r))

    @staticmethod
    def _moment_feld(M, F, xr):
        """t(x) = F/A + α × (x − c), α = I⁻¹·(M + (X_r − c) × F), c Flächenschwerpunkt (wie Rapid-Modus)."""
        def feld(X, n, wJ):
            A = float(wJ.sum())
            c = (wJ[..., None] * X).sum(axis=(0, 1)) / A
            r = X - c
            I = np.eye(3) * float((wJ * np.einsum("...i,...i", r, r)).sum()) - np.einsum("ab,abi,abj->ij", wJ, r, r)
            Mc = M + (np.cross(xr - c, F) if xr is not None else 0.0)
            al = np.linalg.lstsq(I, Mc, rcond=None)[0]
            return F[None, None, :] / A + np.cross(al, r)
        return feld

    def _cload(self, nz, f):
        return {(int(k), d + 1): float(f[i, d]) for i, k in enumerate(nz) for d in range(3) if f[i, d] != 0.0}

    @staticmethod
    def _text_spaeter(r):
        s, p, karte, g = uebersetzung(r.art)
        return f"„{r.anzeige or r.art}“ ({r.art}): {'folgt mit ' + p if s != 'nicht_moeglich' else 'nicht möglich'} – {g}"

    # ------------------------------------------------------------------ Zwangsbedingungen je Knoten
    def _frei_masken(self, schritt):
        """OP2 (B3): je vorgegebenem Wert h die Richtungen (x, y, z), in denen die Wegvorgabe im Lastschritt `schritt`
        frei ist (bc["schritte"][k]["frei"], wie Rapid) → {h: bool-Array (3,)}; leer ohne „frei“."""
        out = {}
        if schritt is None:
            return out
        for h, (bc, _f) in enumerate(self._werte):
            m = schritt_frei(bc, schritt) if isinstance(bc, dict) else None
            if m:
                out[h] = np.asarray(m, dtype=bool)
        return out

    def _ohne_frei(self, zz, masken, knoten):
        """Zeilen (a, h, c) eines Knotens ohne die im Schritt freien Richtungen: eine Zeile, die nur freie Richtungen
        enthält, entfällt; eine Zeile, die freie und gesperrte Richtungen mischt (schräge Normale), lässt sich in CalculiX
        nicht teilweise lösen → NichtUebersetzt mit Text."""
        if not masken:
            return zz
        out = []
        for a, h, c in zz:
            m = masken.get(h) if h is not None else None
            if m is None:
                out.append((a, h, c))
                continue
            an = np.abs(np.asarray(a, float))
            if not np.any(an[~m] > 1e-12):
                continue                                  # Zeile liegt ganz in freien Richtungen → entfällt
            if np.any(an[m] > 1e-12):
                bc = self._werte[h][0]
                raise NichtUebersetzt(
                    f"„{bc.get('display') or 'Verschiebung'}“: im Lastschritt nur einzelne Richtungen „frei“ an einer "
                    f"schrägen Fläche (Knoten {knoten + 1}) – das setzt der Modus Exact nicht um. Alle drei Richtungen frei "
                    "setzen oder im Modus Rapid rechnen.")
            out.append((a, h, c))
        return out

    def _zwang(self, schritt=None):
        """Stufenform je Knoten → (Randwerte [(Knoten, dof, {h: c})], Gleichungen [(Knoten, dof, Terme, {h: c})]).
        `schritt`: Lastschritt, dessen „frei“-Angaben der Wegvorgaben gelten (OP2/B3; None = alle Vorgaben)."""
        masken = self._frei_masken(schritt)
        starr = set()
        for i, (g, ref, rot) in enumerate(self._starr):
            if i not in self._starr_bauteil:
                starr.update(int(k) for k in self._nsets[g])
        rand, gl, widerspruch = [], [], 0
        st_zeilen = {}                                    # UA6: starres Bauteil → [(Knoten, a, h, c)]
        for k, zz in sorted(self._bed.items()):
            zz = self._ohne_frei(zz, masken, k)
            if not zz:
                continue
            if k < self.n0 and self._starr_von[k] >= 0:
                st_zeilen.setdefault(int(self._starr_von[k]), []).extend((k, a, h, c) for a, h, c in zz)
                continue
            if k in starr:
                raise NichtUebersetzt("Ein Knoten gehört zu einer starren Kopplung (Gelenk) und zugleich zu einem anderen "
                                      "Lager oder einer vorgegebenen Verschiebung – Flächen trennen (folgt ggf. mit PR6).")
            hs = sorted({h for _, h, _ in zz if h is not None})
            A = np.array([a for a, _, _ in zz])
            C = np.zeros((len(zz), len(hs)))
            for i, (_, h, c) in enumerate(zz):
                if h is not None:
                    C[i, hs.index(h)] = c
            zeilen, wid = stufenform(A, C)
            widerspruch += len(wid)
            for c, a, rhs in zeilen:
                rechts = {h: float(v) for h, v in zip(hs, rhs) if abs(v) > _NULL}
                andere = [(j, float(a[j])) for j in range(3) if j != c and a[j] != 0.0]
                if not andere:
                    rand.append((k, c + 1, rechts))
                else:
                    gl.append((k, c + 1, andere, rechts))
        for i, zz in sorted(st_zeilen.items()):
            widerspruch += self._zwang_starr(i, zz, rand, gl)
        if self._nachgiebig:
            self._zwang_nachgiebig(rand, gl)
        if widerspruch and schritt is None:
            self.hinweise.append(f"{widerspruch} widersprüchliche Vorgabe(n) an Knoten mehrerer Lager/Verschiebungen "
                                 "übergangen (Lager hat Vorrang vor der Verschiebung 0).")
        return rand, gl

    def _zwang_starr(self, i, zz, rand, gl):
        """UA6: Zeilen a·u_k = c an Knoten eines starren Bauteils über u_k = u_r + θ × (x_k − x_r) als Zeilen in
        (u_r, θ) – a·u_r + ((x_k − x_r) × a)·θ = c –, gemeinsam in die Stufenform (Drehspalten mit der Bauteilgröße L
        skaliert); Ergebnis in rand/gl (Gleichungsterme (Knoten, Richtung, Faktor)). Rückgabe: Zahl der Widersprüche."""
        g, ref, rot = self._starr[i]
        xr = self._extra[ref - self.n0]
        X = self.netz.knoten[np.array([k for k, _, _, _ in zz])]
        L = max(float(np.linalg.norm(np.ptp(self.netz.knoten[self._nsets[g]], axis=0))), 1e-9)
        Ar = np.array([a for _, a, _, _ in zz], float)
        A = np.hstack([Ar, np.cross(X - xr, Ar) / L])
        hs = sorted({h for _, _, h, _ in zz if h is not None})
        C = np.zeros((len(zz), len(hs)))
        for j, (_, _, h, c) in enumerate(zz):
            if h is not None:
                C[j, hs.index(h)] = c
        zeilen, wid = stufenform(A, C)
        var = [(ref, 1), (ref, 2), (ref, 3), (rot, 1), (rot, 2), (rot, 3)]
        fak = np.array([1.0, 1.0, 1.0, L, L, L])         # Faktor zur Drehung θ selbst (Spalte war θ·L)
        for c, a6, rhs in zeilen:
            koef = a6 * fak
            p = koef[c]
            rechts = {h: float(v) / p for h, v in zip(hs, rhs) if abs(v) > _NULL}
            andere = [(var[j][0], var[j][1] - 1, float(koef[j] / p)) for j in range(6) if j != c and a6[j] != 0.0]
            if not andere:
                rand.append((var[c][0], var[c][1], rechts))
            else:
                gl.append((var[c][0], var[c][1], andere, rechts))
        return len(wid)

    # ------------------------------------------------------------------ Lastfall
    def _werte_im_lastfall(self, lastfall):
        """Je Randbedingung (r, bc im Lastfall oder None) – Regeln der Lastfalltabelle des Programms."""
        from src.ui.load_case_table import bc_in_case
        out = []
        for r in self.a.aktive_randbedingungen():
            out.append((r, bc_in_case(r.als_bc(), lastfall)))
        return out

    def _rundung_inkrement(self, k, t0, t1, n_schritte):
        """EX6: größtes Inkrement (Anteil des Teilschritts t0…t1 im Lastschritt k), mit dem eine fein vernetzte
        Kontaktrundung (Netz.kontakt_rundungen) je Inkrement höchstens RUNDUNG_GLEITANTEIL·h_gegen über die Gegenseite
        gleitet; Weg = Wegvorgaben, die das Bauteil der Rundung gegenüber dem Gegenstück bewegen (Teilschritte laufen
        linear). 1.0 ohne Rundung, ohne Gleiten oder bei kleinem Weg."""
        rund = [r for r in (getattr(self.netz, "kontakt_rundungen", None) or []) if r.get("gegen")]
        if not rund:
            return 1.0
        from src.praezise.vorlauf import _wegvorgaben
        a = self.a
        weg = _wegvorgaben(a)
        teil_fl = {f.nummer: f.bauteil for f in a.flaechen}
        best = 1.0
        for r in rund:
            t_r = teil_fl.get(int(r["flaeche"]))
            t_g = {teil_fl.get(int(n)) for n in r["gegen"]}
            v = np.zeros(3)
            for t, w, bc in weg:
                if w.size != 3 or t_r is None:
                    continue
                f1 = schritt_faktor(bc, k, n_schritte)
                f0 = schritt_faktor(bc, k - 1, n_schritte) if k > 1 else 0.0
                df = (f1 - f0) * (t1 - t0)                    # linear im Teilschritt
                for tg in t_g:
                    if (t_r in t) != (tg in t):
                        v += (1.0 if t_r in t else -1.0) * w * df
                        break
            L = float(np.linalg.norm(v))
            h = float(r.get("h_gegen") or 0.0)
            if L > 1e-12 and h > 0:
                best = min(best, RUNDUNG_GLEITANTEIL * h / L)
        fen = getattr(self, "_rundung_fen", None)
        if best < 1.0 and fen is not None:                    # mit Rapid-Vorlauf: nur, wo die Rundung berührt
            T0, T1 = (k - 1) + t0, (k - 1) + t1
            if not any(T0 < b - 1e-9 and T1 > a_ + 1e-9 for a_, b in fen):
                return 1.0
        return best

    def _rundung_fenster(self, lastfall):
        """EX6: Zeitfenster (Programmzeit), in denen der Kontaktort im Rapid-Vorlauf an einer fein vernetzten Kontaktrundung
        liegt (Abstand ≤ Radius + 2 Voxelkanten zu ihren Knoten), je ein Vorlauf-Bild davor und danach. None ohne Vorlauf
        (dann gilt die kleine Schrittweite überall, wo die Rundung gleitet)."""
        from src.praezise.vorlauf import fuer_lastfall
        v = fuer_lastfall(self.a.vorlauf, lastfall)
        rund = [r for r in (getattr(self.netz, "kontakt_rundungen", None) or []) if r.get("gegen")]
        if not v or not rund or not v.get("teilschritte"):
            return None
        teil_fl = {f.nummer: f.bauteil for f in self.a.flaechen}
        X = np.asarray(self.netz.knoten, float)
        orte = []
        for r in rund:
            t6 = self.netz.flaechen_tri.get(int(r["flaeche"]))
            if t6 is not None and len(t6):
                orte.append((teil_fl.get(int(r["flaeche"])), X[np.unique(np.asarray(t6))], float(r.get("radius") or 0.0)))
        bilder = sorted(v["teilschritte"], key=lambda t: float(t["zeit"]))
        voxel = max((float(t.get("h") or 0.0) for t in bilder), default=0.0)
        nah = []
        for t in bilder:
            ja = False
            for b in t.get("kontakte") or []:
                for teil, P, rad in orte:
                    o = b.get("ort") if int(b.get("seite", -1)) == teil else b.get("ort_gegen")
                    if o is not None and float(np.min(np.linalg.norm(P - np.asarray(o, float), axis=1))) <= rad + 2 * voxel:
                        ja = True
            nah.append(ja)
        zeiten = [float(t["zeit"]) for t in bilder]
        fen = []
        for i, ja in enumerate(nah):
            if ja:
                a_, b = zeiten[max(i - 1, 0)], zeiten[min(i + 1, len(zeiten) - 1)]
                if fen and a_ <= fen[-1][1] + 1e-9:
                    fen[-1][1] = max(fen[-1][1], b)
                else:
                    fen.append([a_, b])
        return fen

    def schreibe(self, pfad, lastfall=1):
        """Eine .inp-Datei für Lastfall `lastfall` mit allen Lastschritten. Rückgabe: Pfad."""
        a, netz = self.a, self.netz
        for k in a.kontakte:
            if k.art not in KONTAKT_UEBERSETZUNG:
                raise NichtUebersetzt(f"Kontakt Bauteil {k.bauteil_a + 1} ↔ {k.bauteil_b + 1}: unbekannte Kontaktart "
                                      f"„{k.art}“.")
        fehler = a.pruefen()
        if fehler:
            raise AuftragFehler("Auftrag fehlerhaft: " + " ".join(fehler))
        if hat_gummi(a):            # PR5: Gummi immer mit großen Verformungen (Anwender stellt nichts ein)
            a.rechnung.grosse_verformung = True
        n_schritte = len(a.lastschritte)
        bcs = self._werte_im_lastfall(lastfall)
        self._starre_bauteile()
        lasten, temp = [], []
        for r, bc in bcs:
            if bc is None:
                continue
            if r.typ == "support":
                self._lager(r, bc)
            elif r.typ == "displacement":
                self._verschiebung(r, bc)
            elif r.typ == "temperature":
                temp.append((r, bc))
            else:
                lasten.append((r, bc, self._last(r, bc)))
        for r, bc in temp:
            teile = range(len(a.bauteile)) if r.bauteil is None else [r.bauteil]
            for t in teile:
                if not a.bauteile[t].werkstoff.alpha:
                    raise AuftragFehler(f"Temperaturänderung an „{a.bauteile[t].name}“: der Werkstoff braucht α "
                                        "(Wärmedehnzahl).")
        self._lasten, self._n_schritte = lasten, n_schritte
        self._verlauf_gruppen(bcs)
        rand, gleichungen = self._zwang()
        # OP2 (B3): Randwerte je Lastschritt, wenn eine Wegvorgabe dort (teilweise) „frei“ ist; Gleichungen müssen gleich
        # bleiben (CalculiX kennt *EQUATION nur im ganzen Modell)
        rand_schritt = {}
        for s_ in a.lastschritte:
            if self._frei_masken(s_.nummer):
                r_k, gl_k = self._zwang(s_.nummer)
                if repr(gl_k) != repr(gleichungen):
                    raise NichtUebersetzt(
                        f"Lastschritt {s_.nummer}: eine Wegvorgabe ist „frei“ an Knoten, die zugleich an einem schrägen Lager "
                        "oder einer Kopplung hängen – das setzt der Modus Exact nicht um. Bitte im Modus Rapid rechnen.")
                rand_schritt[s_.nummer] = r_k
        # inhomogene Gleichungen: Hilfsknoten je vorgegebenem Wert w_h (Freiheitsgrad 1 = Faktor im Schritt)
        h_knoten = {}
        for _, _, _, rechts in gleichungen:
            for h in rechts:
                if h not in h_knoten:
                    h_knoten[h] = self._hilfsknoten(np.zeros(3))
        # Kontakt (PR6): Flächenpaare im Netz, Nebenseite, Steifigkeit; Schrauben: Vorspannknoten; freie Bauteile: weiche
        # Federn in einem Vorschritt (Doku 51 § 10)
        from src.praezise import kontakt as KT
        self.paare = KT.paare(netz, a) if any(k.art != "bonded" for k in a.kontakte) else []
        for p in self.paare:
            self.hinweise += [h for h in p.hinweise if h not in self.hinweise]
        self.schrauben = self._schrauben(lastfall)
        self.federn_vor = self._starrkoerper_federn() if self.paare else []
        self._moden_gleichungen(self._starrkoerper_pruefung(), gleichungen)   # SK1: frei beweglich – wie Rapid melden
        self.vorschritt = 1 if self.federn_vor else 0
        # PK5: Gummi im Kontakt → kleine Inkremente; Übermaß eines weichen Teils baut CalculiX im ersten Schritt linear ab
        self.gummi_kontakt = any(a.bauteile[t].werkstoff.verhalten == "hyperelastisch" for p in self.paare
                                 for t in (p.neben_teil, p.haupt_teil))
        self.plastik_kontakt = any(a.bauteile[t].werkstoff.verhalten == "elastisch_plastisch" for p in self.paare
                                   for t in (p.neben_teil, p.haupt_teil))
        self._rapid_teile = {}                          # EX1/E6: Lastschritt → Zahl der Rapid-Teilschritte (Vorlauf)
        from src.praezise.vorlauf import fuer_lastfall
        for t_ in (fuer_lastfall(a.vorlauf, lastfall) or {}).get("teilschritte") or []:
            self._rapid_teile[int(t_["schritt"])] = self._rapid_teile.get(int(t_["schritt"]), 0) + 1

        z = [f"*HEADING\nPraezisionsrechnung {a.name}, Lastfall {lastfall}".encode("ascii", "replace").decode()]
        z.append("*NODE, NSET=NALL")
        ids = np.arange(1, len(netz.knoten) + 1)
        z.append("\n".join(f"{i}, {x:.10g}, {y:.10g}, {w:.10g}" for i, (x, y, w) in zip(ids, netz.knoten)))
        if self._extra:
            z.append("*NODE, NSET=NHILF")
            z.append("\n".join(f"{self.n0 + i + 1}, {p[0]:.10g}, {p[1]:.10g}, {p[2]:.10g}" for i, p in enumerate(self._extra)))
        for t in range(len(a.bauteile)):
            sel = np.nonzero(netz.tet_teil == t)[0]
            if not len(sel):
                raise AuftragFehler(f"Bauteil „{a.bauteile[t].name}“ hat keine Elemente.")
            z.append(f"*ELEMENT, TYPE=C3D10, ELSET=T{t}")
            z.append("\n".join(", ".join(map(str, [e + 1, *(netz.tets[e] + 1)])) for e in sel))
            self._nset(f"NT{t}", netz.tets[sel].ravel())
        z.append("*ELSET, ELSET=EALL\n" + ", ".join(f"T{t}" for t in range(len(a.bauteile))))
        feder_karten = []
        e_naechst = len(netz.tets) + 1
        orient = []
        for name, kn, kk, nrm in self._federn:
            # EX1/R8: SPRING1 je Knoten im örtlichen System (x = Flächennormale, *ORIENTATION): Richtung 1 = Bettung k,
            # 2 und 3 = FEDER_TANGENTIAL·k. Knoten gleicher Steifigkeit (10 Stellen) und Normale (1e-9) teilen eine Karte.
            st = 10 - int(np.floor(np.log10(max(kk.max(), 1e-300))))
            schl = np.column_stack([np.round(kk, st), np.round(nrm, 9)])
            werte, inv = np.unique(schl, axis=0, return_inverse=True)
            inv = np.asarray(inv).ravel()
            for j, w_ in enumerate(werte):
                knj = kn[inv == j]
                n_ = nrm[inv == j][0]
                t1 = np.cross(n_, np.eye(3)[int(np.argmin(np.abs(n_)))])
                t1 /= np.linalg.norm(t1)
                on = f"O{name}_{j}"
                orient.append(f"*ORIENTATION, NAME={on}\n" + ", ".join(_z(v) for v in (*n_, *t1)))
                for d, kw in ((1, w_[0]), (2, FEDER_TANGENTIAL * w_[0]), (3, FEDER_TANGENTIAL * w_[0])):
                    es = f"{name}_{d}_{j}"
                    z.append(f"*ELEMENT, TYPE=SPRING1, ELSET={es}")
                    z.append("\n".join(f"{e_naechst + i}, {int(k) + 1}" for i, k in enumerate(knj)))
                    e_naechst += len(knj)
                    feder_karten.append(f"*SPRING, ELSET={es}, ORIENTATION={on}\n{d}\n{_z(kw)}")
        for i, fv in enumerate(self.federn_vor):          # weiche Federn zum Hilfsknoten (nur im Vorschritt gehalten)
            for d in (1, 2, 3):
                es = f"FV{i}_{d}"
                z.append(f"*ELEMENT, TYPE=SPRING2, ELSET={es}")
                z.append("\n".join(f"{e_naechst + j}, {int(k) + 1}, {int(h_) + 1}"
                                   for j, (k, h_) in enumerate(zip(fv["knoten"], fv["hilf"]))))
                e_naechst += len(fv["knoten"])
                feder_karten.append(f"*SPRING, ELSET={es}\n{d}, {d}\n{_z(fv['k'])}")
        for i, fv in enumerate(self.federn_vor):          # KT2 (K1): sehr weiche Federn gegen Grund, alle Schritte
            if not fv.get("k_stab"):
                continue
            for d in (1, 2, 3):
                es = f"FS{i}_{d}"
                z.append(f"*ELEMENT, TYPE=SPRING1, ELSET={es}")
                z.append("\n".join(f"{e_naechst + j}, {int(k) + 1}" for j, k in enumerate(fv["knoten"])))
                e_naechst += len(fv["knoten"])
                feder_karten.append(f"*SPRING, ELSET={es}\n{d}\n{_z(fv['k_stab'])}")
        for e in self._nachgiebig:                        # RP1: Messfeder der nachgiebigen Fernpunkte (R – G, Richtung 1)
            es = f"F{e['name']}"
            z.append(f"*ELEMENT, TYPE=SPRING2, ELSET={es}\n{e_naechst}, {e['R'] + 1}, {e['G'] + 1}")
            e_naechst += 1
            feder_karten.append(f"*SPRING, ELSET={es}\n1, 1\n{_z(e['k'])}")
        for name, k in self._nsets.items():
            z.append(f"*NSET, NSET={name}\n{_zeilen(k + 1)}")
        z += KT.verbund_tie_karten(netz, a)               # KT2 (K3): Verbund nur auf gewählten Flächen (*TIE)
        for p in self.paare:                              # Kontakt Fläche zu Fläche (PR6)
            el, sd = netz.elementseiten(p.flaechen_neben)
            wahl = p.aktiv_neben if p.art == "no_separation" else p.wahl_neben   # ohne Abheben: nur, was gegenüberliegt
            if wahl is not None:
                el, sd = el[wahl], sd[wahl]
            z.append(f"*SURFACE, NAME=KN{p.index}, TYPE=ELEMENT\n" + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el, sd)))
            el, sd = netz.elementseiten(p.flaechen_haupt)
            fl_tri = np.concatenate([np.full(len(netz.flaechen_tri[n]), n, np.int64) for n in p.flaechen_haupt
                                     if len(netz.flaechen_tri.get(n, ()))])
            if p.wahl_haupt is not None:
                el, sd, fl_tri = el[p.wahl_haupt], sd[p.wahl_haupt], fl_tri[p.wahl_haupt]
            # PK1, Kontakt nach wahrem Abstand: nach einem Befund der Spaltprüfung je Hauptfläche ein eigenes Paar, damit
            # die Fläche, gegen deren Verlängerung CalculiX misst, abgeschaltet werden kann (*MODEL CHANGE)
            if p.index in self.kontakt_ablauf.get("je_flaeche", ()):
                self.haupt_flaechen[p.index] = [(int(n), f"KH{p.index}_{int(n)}") for n in np.unique(fl_tri)]
            else:
                self.haupt_flaechen[p.index] = [(None, f"KH{p.index}")]
            for n, name in self.haupt_flaechen[p.index]:
                m = np.ones(len(el), bool) if n is None else fl_tri == n
                z.append(f"*SURFACE, NAME={name}, TYPE=ELEMENT\n"
                         + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el[m], sd[m])))
            beh = "TIED" if p.art == "no_separation" else "LINEAR"
            z.append(f"*SURFACE INTERACTION, NAME=KI{p.index}\n*SURFACE BEHAVIOR, PRESSURE-OVERCLOSURE={beh}\n{_z(p.K)}")
            if p.art == "frictional" and p.mu > 0:
                z.append(f"*FRICTION\n{_z(p.mu)}, {_z(p.lam)}")
            elif p.art == "no_separation":                # CalculiX verlangt bei TIED eine Haftsteifigkeit (μ ohne Wirkung)
                z.append(f"*FRICTION\n0.1, {_z(p.lam)}")
            for _, name in self.haupt_flaechen[p.index]:
                z.append(f"*CONTACT PAIR, INTERACTION=KI{p.index}, TYPE=SURFACE TO SURFACE\nKN{p.index}, {name}")
            # PK1, Rollentausch an der Kante: Fläche F der Hauptseite als Nebenseite gegen die bisherige Nebenseite als
            # Hauptseite (Kante auf Fläche: die Kante muss auf der Nebenseite liegen); erst ab dem Ereignis eingeschaltet
            umk = sorted({int(e[3]) for e in self.kontakt_ablauf.get("ereignisse", ()) if e[2] == p.index
                          and e[4] == "UMKEHREN"})
            if umk:
                el_n, sd_n = netz.elementseiten(p.flaechen_neben)
                nv_n = netz.dreiecke_normalen(p.flaechen_neben)
                if wahl is not None:
                    el_n, sd_n, nv_n = el_n[wahl], sd_n[wahl], nv_n[wahl]
                nv_n = nv_n / np.maximum(np.linalg.norm(nv_n, axis=1), 1e-300)[:, None]
                for n in umk:
                    el_u, sd_u = netz.elementseiten([n])
                    n_f = netz.dreiecke_normalen([n]).sum(axis=0)
                    n_f /= max(np.linalg.norm(n_f), 1e-300)
                    # Hauptseite des umgekehrten Paars: nur Dreiecke der Gegenseite, die Fläche n frontal gegenüberliegen
                    # (Normalen höchstens 45° von entgegengesetzt) – sonst misst CalculiX die Punkte von n gegen die
                    # Verlängerung einer Seitenfläche (P18: Stirnfläche des Gegenstücks, R_x 22 statt 3 N, Doku 33 „PK1“)
                    m = nv_n @ n_f < -FRONTAL_COS
                    z.append(f"*SURFACE, NAME=KU{p.index}_{n}, TYPE=ELEMENT\n"
                             + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el_u, sd_u)))
                    z.append(f"*SURFACE, NAME=KG{p.index}_{n}, TYPE=ELEMENT\n"
                             + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el_n[m], sd_n[m])))
                    z.append(f"*CONTACT PAIR, INTERACTION=KI{p.index}, TYPE=SURFACE TO SURFACE\nKU{p.index}_{n}, "
                             f"KG{p.index}_{n}")
                    self.umgekehrt[(p.index, n)] = (f"KU{p.index}_{n}", f"KG{p.index}_{n}")
        for b in self.schrauben:                          # Vorspannschnitt (PR6): oben = unten − v·n je Knotenpaar
            zz = []                                       # (v = Verkürzung, Freiheitsgrad 1 des Vorspannknotens)
            for u, o in b["paare"]:
                for d in range(3):
                    terme = [(o, d + 1, 1.0), (u, d + 1, -1.0)] + ([(b["ref"], 1, float(b["normale"][d]))]
                                                                   if abs(b["normale"][d]) > 1e-12 else [])
                    zz.append(str(len(terme)))
                    zz.append(", ".join(f"{k + 1}, {dd}, {_z(c)}" for k, dd, c in terme))
            z.append("*EQUATION\n" + "\n".join(zz))
        # GW2: ohne große Verformungen die starre Kopplung (Fernpunkt, Gelenk, starre Kopplung) als LINEARE Gleichungen wie
        # Rapid – u_i = U + θ × (x_i − X_r). *RIGID BODY verfälschte an der Spindel (Gewindekontakt, Drehung z frei) die
        # Momentübertragung: Drehmoment −7,5 Nm → Axialkraft 10 344 / 13 171 N je nach Lastfläche statt 11 781 N, Momente am
        # Drehknoten ohne Gegenmoment; linear 11 774 N (−0,05 %), Bilanz geschlossen (Doku 33 „GW2“); mit Reibung μ 0,1
        # Reibwinkel +0,4 % zur Handrechnung. Nur MIT Kontakt (reibungsfrei/Reibung: CalculiX iteriert, die Karte wirkt dann
        # nichtlinear); ohne Kontakt stimmt *RIGID BODY (H9, P31 validiert) und bleibt. Starre Bauteile und große Verformungen
        # behalten *RIGID BODY (große Drehungen).
        mit_kontakt_ = any(getattr(k, "art", "") in ("frictionless", "frictional") for k in a.kontakte)
        linear_ = mit_kontakt_ and not a.rechnung.grosse_verformung
        for i_st, (g, ref, rot) in enumerate(self._starr):
            if not linear_ or i_st in self._starr_bauteil:
                z.append(f"*RIGID BODY, NSET={g}, REF NODE={ref + 1}, ROT NODE={rot + 1}")
                continue
            # lineare starre Kopplung – θ = Verschiebung des Drehknotens (wie die Drehfreiheitsgrade bei *RIGID BODY)
            xr_ = netz.knoten[ref] if ref < self.n0 else self._extra[ref - self.n0]
            zz = []
            for k in sorted(int(x) for x in self._nsets[g]):
                rr = np.asarray(netz.knoten[k], float) - np.asarray(xr_, float)
                # (θ × r)_x = θy rz − θz ry ; _y = θz rx − θx rz ; _z = θx ry − θy rx
                rot_terme = {1: [(2, rr[2]), (3, -rr[1])], 2: [(3, rr[0]), (1, -rr[2])], 3: [(1, rr[1]), (2, -rr[0])]}
                for d in (1, 2, 3):
                    terme = [(k, d, 1.0), (ref, d, -1.0)] + [(rot, dr, -c) for dr, c in rot_terme[d] if abs(c) > 1e-14]
                    zz.append(str(len(terme)))
                    flach = [f"{n + 1}, {dd}, {_z(c)}" for n, dd, c in terme]
                    zz.append("\n".join(", ".join(flach[i:i + 4]) for i in range(0, len(flach), 4)))
            z.append("*EQUATION\n" + "\n".join(zz))
        if gleichungen:
            z.append("*EQUATION")
            for k, d, andere, rechts in gleichungen:
                terme = ([(k, d, 1.0)] + [(t[0], t[1] + 1, t[2]) if len(t) == 3 else (k, t[0] + 1, t[1]) for t in andere]
                         + [(h_knoten[h], 1, -c) for h, c in rechts.items()])
                z.append(str(len(terme)))
                flach = [f"{n + 1}, {dd}, {_z(c)}" for n, dd, c in terme]
                z.append("\n".join(", ".join(flach[i:i + 4]) for i in range(0, len(flach), 4)))
        for t, b in enumerate(a.bauteile):
            z.append(werkstoff_karten(b.werkstoff, f"M{t}"))
            z.append(f"*SOLID SECTION, ELSET=T{t}, MATERIAL=M{t}")
        z += orient + feder_karten
        # Temperaturen: ohne temperaturabhängige Werkstoffe ΔT ab 0 (wie bisher); mit Datensätzen je Temperatur absolute
        # Knotentemperaturen in °C = Basistemperatur des Werkstoffs + ΔT (Auswahl des Datensatzes je Lastfall und Schritt).
        # Die Wärmedehnung α·(T − T_Anfang) ist in beiden Fällen gleich. Bauteile mit Temperaturdaten zuletzt: an
        # gemeinsamen Knoten (Verbund) gilt ihre Temperatur.
        nb = len(a.bauteile)
        tab_teile = [t for t in range(nb) if temperaturabhaengig(a.bauteile[t].werkstoff)]
        T0 = np.array([a.bauteile[t].werkstoff.basistemperatur() if t in tab_teile else T_STANDARD for t in range(nb)])
        reihe = [t for t in range(nb) if t not in tab_teile] + tab_teile
        # TM4 (Doku 60 § 4.4): berechnetes Temperaturfeld aus der Wärmerechnung. Es gilt statt „ΔT je Bauteil“ (die Prüfliste
        # meldet beides) und wird als absolute Knotentemperatur T = T_Bezug + ΔT geschrieben, Anfangstemperatur überall
        # T_Bezug: die Wärmedehnung ist α·(T − T_Bezug), temperaturabhängige Werkstoffe werten an der berechneten Temperatur aus.
        wf = {k_: np.asarray(v_, float) for k_, v_ in (self.waerme_dt or {}).items()} or None
        tb = float(self.waerme_bezug)
        if wf:
            self.dt_ignoriert = any(float(bc.get("value") or 0.0) != 0.0 for _r, bc in temp)   # ΔT je Bauteil nicht angewendet
            temp = []
            for t in range(nb):
                dt_t = [float(np.abs(v_[np.unique(netz.tets[netz.tet_teil == t])]).max()) for v_ in wf.values()]
                if max(dt_t, default=0.0) > 1e-9 and not a.bauteile[t].werkstoff.alpha:
                    raise AuftragFehler(f"Temperaturfeld an „{a.bauteile[t].name}“: der Werkstoff braucht α "
                                        "(Wärmedehnzahl), sonst ist die Wärmedehnung aus der berechneten Temperatur nicht möglich.")
        mit_T = bool(temp) or bool(tab_teile) or bool(wf)
        # EX1/E2: Hilfsknoten (NHILF, z. B. Vorschritt-Federn SPRING2) brauchen ebenfalls eine Temperatur, sonst bricht
        # CalculiX mit „checktemp: no initial temperature“ ab; sie liegen in keinem Element, der Wert wirkt nicht.
        t_hilf = [f"NHILF, {_z(tb if wf else (T0[reihe[0]] if tab_teile else 0.0))}"] if self._extra else []
        if wf:
            z.append("*INITIAL CONDITIONS, TYPE=TEMPERATURE\n" + "\n".join([f"NALL, {_z(tb)}"] + t_hilf))
        elif tab_teile:
            z.append("*INITIAL CONDITIONS, TYPE=TEMPERATURE\n"
                     + "\n".join(t_hilf + [f"NT{t}, {_z(T0[t])}" for t in reihe]))
        elif temp:
            z.append("*INITIAL CONDITIONS, TYPE=TEMPERATURE\n" + "\n".join(["NALL, 0.0"] + t_hilf))
        nl = ist_nichtlinear(a)
        # XS1 (N96): mit `ausgabe.stellungen` jedes Inkrement schreiben (Zwischenschritte), die Schrittweite bleibt
        je_inkrement = a.ausgabe.inkremente == "alle" or bool(getattr(a.ausgabe, "stellungen", False))
        frequenz = "" if not nl else f", FREQUENCY={1 if je_inkrement else FREQUENZ_SCHRITTENDE}"
        # PK1: Lastschritte an den Zeitpunkten der Kontakt-Ereignisse teilen (Teilschritte τ0 … τ1; Lasten und Lager laufen
        # linear wie im ungeteilten Schritt), am Anfang eines Teilschritts Kontaktpaare ab- bzw. zuschalten
        ereignisse = list(self.kontakt_ablauf.get("ereignisse", ()))
        teilung = {}
        for k_e, tau, *_ in ereignisse:
            if 1e-9 < tau < 1.0 - 1e-9:
                teilung.setdefault(int(k_e), set()).add(round(float(tau), 9))
        # EX1/E5: Laststufen der Option „ein Schritt“ als Teilschritt-Grenzen im ersten Lastschritt – jede Stufe ist ein
        # Schrittende, das CalculiX genau trifft (vorher nächstliegendes Inkrement, z. B. 62 % statt 50 %)
        v_ = VOR_ANTEIL if self.vorschritt else 0.0
        for g_ in a.ausgabe.zwischenstufen or []:
            tau = (float(g_) - v_) / (1.0 - v_)
            if 1e-6 < tau < 1.0 - 1e-6:
                teilung.setdefault(a.lastschritte[0].nummer, set()).add(round(tau, 9))
        # EX6: mit Rapid-Vorlauf kleine Inkremente nur, solange der Kontakt an einer feinen Kontaktrundung liegt – die
        # Fenstergrenzen werden Teilschritt-Grenzen
        self._rundung_fen = self._rundung_fenster(lastfall)
        for a_, b in self._rundung_fen or []:
            for T in (a_, b):
                k_ = max(1, int(np.ceil(T - 1e-9)))
                tau = T - (k_ - 1)
                if 1e-6 < tau < 1.0 - 1e-6 and k_ <= len(a.lastschritte):
                    teilung.setdefault(a.lastschritte[k_ - 1].nummer, set()).add(round(tau, 9))
        n_zt = int(getattr(a.ausgabe, "zwischen_teile", None) or 0)
        if nl and n_zt > 1:                               # GW2: Teilstufen wie Rapid (Startfrage 5 oder 10 je Lastschritt)
            for s in a.lastschritte:
                teilung.setdefault(s.nummer, set()).update(round(i_ / n_zt, 9) for i_ in range(1, n_zt))
        ablauf = [(a.lastschritte[0], True, 0.0, 1.0)] * self.vorschritt
        for s in a.lastschritte:
            grenzen = [0.0] + sorted(teilung.get(s.nummer, ())) + [1.0]
            ablauf += [(s, False, t0, t1) for t0, t1 in zip(grenzen[:-1], grenzen[1:])]
        self.teilschritte = [(s.nummer, t0, t1, vor) for s, vor, t0, t1 in ablauf]
        self.steuerung = []                               # UK1: je ccx-Schritt (Start, größtes Inkrement) für die Restzeit
        vorher = set()                                    # im vorigen Schritt gehaltene Freiheitsgrade (OP=NEW nötig?)
        t_null = np.zeros(self.n0)                        # TM4: Temperaturfeld ΔT = 0
        t_letzt = t_null                                  # zuletzt geschriebenes ΔT-Feld (Anfangstemperatur = T_Bezug)
        for s, vor, t0, t1 in ablauf:
            k = s.nummer

            def anteil(fk, f0):
                """Wert am Ende dieses (Teil-)Schritts: Vorschritt kleiner Anteil (Kontakt schließen), sonst linear vom Wert
                am Ende des vorigen Schritts f0 zum Zielwert fk."""
                return fk * VOR_ANTEIL if vor else (fk if t1 >= 1.0 else f0 + t1 * (fk - f0))

            def fak(bc):
                fk = schritt_faktor(bc, k, n_schritte)
                f0 = (schritt_faktor(bc, k - 1, n_schritte) if k > 1
                      else (fk * VOR_ANTEIL if self.vorschritt else 0.0))
                return anteil(fk, f0)
            kopf = "*STEP" + (", NLGEOM" if a.rechnung.grosse_verformung else "") + (f", INC={s.inkremente_max}" if nl else "")
            z.append(kopf)
            z.append(f"*STATIC, SOLVER={self.loeser}")
            if nl:
                standard = (GUMMI_KONTAKT_INKREMENT if self.gummi_kontakt
                            else PLASTIK_KONTAKT_INKREMENT if self.plastik_kontakt and not vor
                            else NL_INKREMENT_VERLAUF if a.ausgabe.inkremente == "alle"
                            else KONTAKT_INKREMENT if self.paare else NL_INKREMENT)
                eigene = (s.inkrement_start, s.inkrement_max) not in ((1.0, 1.0), NL_INKREMENT[::2])
                i0, imin, imax = (s.inkrement_start, s.inkrement_min, s.inkrement_max) if eigene else standard
                if vor and not eigene and standard is KONTAKT_INKREMENT:   # PK6: 1 % der Last nur zum Schließen des Kontakts
                    i0, imax = VORSCHRITT_INKREMENT[0], VORSCHRITT_INKREMENT[2]    # (Gummi, eigene Werte, Verlauf bleiben)
                if standard is NL_INKREMENT_VERLAUF and not eigene and not vor and t0 == 0.0 and k >= 2:
                    i0 = VERLAUF_FOLGESTART                       # UK3: Folgeschritte starten mit dem größten Inkrement
                # (mit Zwischenschritten – Programm: Stellungen – ist der Standard NL_INKREMENT_VERLAUF, sonst KONTAKT_INKREMENT)
                if (standard is KONTAKT_INKREMENT or (standard is NL_INKREMENT_VERLAUF and self.paare)) \
                        and not eigene and not vor:
                    d_r = self._rundung_inkrement(k, t0, t1, n_schritte)
                    if d_r < imax:                                  # EX6: Gleiten über eine feine Kontaktrundung
                        i0 = imax = d_r
                        n_inc = int(np.ceil(1.0 / d_r)) + 50
                        if n_inc > s.inkremente_max:
                            z[-2] = kopf.replace(f"INC={s.inkremente_max}", f"INC={n_inc}")
                if standard is PLASTIK_KONTAKT_INKREMENT and not eigene:
                    if self._rapid_teile.get(k):                    # Schrittweite der Rapid-Teilschritte
                        i0 = imax = min(max(1.0 / self._rapid_teile[k], PLASTIK_KONTAKT_GRENZEN[0]),
                                        PLASTIK_KONTAKT_GRENZEN[1])
                    if t1 - t0 < 1.0 - 1e-9:                        # Teilschritt (Kontakt-Ereignis): gleiche Weglänge
                        i0, imax = min(1.0, i0 / (t1 - t0)), min(1.0, imax / (t1 - t0))
                z.append(f"{_z(i0)}, 1.0, {_z(imin)}, {_z(imax)}")
                z.append(STEUERUNG_INKREMENTE)
                self.steuerung.append((float(i0), float(imax)))
            else:
                self.steuerung.append((1.0, 1.0))
            mc = {"REMOVE": [], "ADD": []}                  # PK1: Kontaktpaare ab-/zuschalten (Kontakt nach wahrem Abstand)
            if (s, vor, t0, t1) == ablauf[0]:               # umgekehrte Paare bis zu ihrem Ereignis aus
                for (i_p, fl), (ku, kg) in self.umgekehrt.items():
                    if not any(e[2] == i_p and e[3] == fl and e[4] == "UMKEHREN" and int(e[0]) == 1 and e[1] <= 1e-9
                               and not self.vorschritt for e in ereignisse):
                        mc["REMOVE"].append(f"{ku}, {kg}")
                        self._aus.add(ku)
            if not vor:
                # PV1: Vorlauf-Ereignis und spätere Korrektur können dieselbe Fläche zur selben Zeit mehrfach schalten (ADD und
                # UMKEHREN) – Ereignisse der Reihe nach anwenden, nur den Unterschied zum Zustand davor schreiben
                vorher_aus, zeile = set(self._aus), {}
                for k_e, tau, i_p, fl, art in ereignisse:
                    if (int(k_e) == k and abs(tau - t0) < 1e-9) or (t0 == 0.0 and int(k_e) == k - 1 and tau >= 1.0 - 1e-9):
                        name = next((nm for n, nm in self.haupt_flaechen.get(i_p, ()) if n == fl), None)
                        if name is None:
                            continue
                        zeile[name] = f"KN{i_p}, {name}"
                        if art in ("REMOVE", "UMKEHREN"):
                            self._aus.add(name)
                        else:
                            self._aus.discard(name)
                        if art == "UMKEHREN" and (i_p, fl) in self.umgekehrt:
                            ku, kg = self.umgekehrt[(i_p, fl)]
                            zeile[ku] = f"{ku}, {kg}"
                            self._aus.discard(ku)
                mc["REMOVE"] += [z_ for n_, z_ in zeile.items() if n_ in self._aus and n_ not in vorher_aus]
                mc["ADD"] += [z_ for n_, z_ in zeile.items() if n_ not in self._aus and n_ in vorher_aus]
            # EX1: CalculiX liest unter *MODEL CHANGE, TYPE=CONTACT PAIR nur die erste Datenzeile („Card image cannot be
            # interpreted“ für weitere) – je Paar eine eigene Karte, sonst fehlt das Paar und *CONTACT PRINT bricht ab (P18)
            for art, zz in mc.items():
                for zeile_ in zz:
                    z.append(f"*MODEL CHANGE, TYPE=CONTACT PAIR, {art}\n{zeile_}")
            w = [fak(bc) * f for bc, f in self._werte]
            rz = []
            for n, d, rechts in rand_schritt.get(k, rand):   # OP2 (B3): ohne die in diesem Schritt freien Richtungen
                v = sum(c * w[h] for h, c in rechts.items())
                rz.append((n, d, v))
            zeilen_r = []
            i = 0
            while i < len(rz):                               # n, 1, 3, 0 statt drei Zeilen, wenn alle drei 0
                n, d, v = rz[i]
                if (d == 1 and i + 2 < len(rz) and rz[i + 1][:2] == (n, 2) and rz[i + 2][:2] == (n, 3)
                        and v == rz[i + 1][2] == rz[i + 2][2] == 0.0):
                    zeilen_r.append(f"{n + 1}, 1, 3, 0")
                    i += 3
                    continue
                zeilen_r.append(f"{n + 1}, {d}, {d}, {_z(v)}")
                i += 1
            zeilen_r += [f"{hk + 1}, 1, 1, {_z(w[h])}" for h, hk in h_knoten.items()]
            # Schrauben (Doku 48 § 3.2): vor dem Anziehschritt Vorspannknoten 0 (Schraube ganz, spannungslos), im
            # Anziehschritt Kraft F, danach Verkürzung festgehalten (FIXED, Kraft folgt aus der Steifigkeit)
            fest_jetzt, fixiert = {(n, d) for n, d, _v in rz}, []      # OP2: entfällt eine Sperre → OP=NEW
            for b in self.schrauben:
                if b["kraft"] is None or k < b["schritt"]:
                    zeilen_r.append(f"{b['ref'] + 1}, 1, 1, 0")
                    fest_jetzt.add((b["ref"], 1))
                elif k > b["schritt"]:
                    fixiert.append(f"{b['ref'] + 1}, 1, 1")
                    fest_jetzt.add((b["ref"], 1))
            if vor:
                for fv in self.federn_vor:
                    for h_ in fv["hilf"]:
                        zeilen_r.append(f"{int(h_) + 1}, 1, 3, 0")
                        fest_jetzt.add((int(h_), 1))
            neu = bool(vorher - fest_jetzt)
            vorher = fest_jetzt
            if zeilen_r:
                z.append(("*BOUNDARY, OP=NEW\n" if neu else "*BOUNDARY\n") + "\n".join(zeilen_r))
            if fixiert:
                z.append("*BOUNDARY, FIXED\n" + "\n".join(fixiert))
            cl, dl, gr = {}, {}, []
            for b in self.schrauben:
                if b["kraft"] is not None and k >= b["schritt"]:
                    cl[(b["ref"], 1)] = (b["kraft"] * anteil(1.0, VOR_ANTEIL if self.vorschritt and k == 1 else 0.0)
                                         if k == b["schritt"] else 0.0)
            for r, bc, (art, daten) in lasten:
                f = fak(bc)
                if art == "cload":
                    for key, v in daten.items():
                        cl[key] = cl.get(key, 0.0) + v * f
                elif art == "dload":
                    for key, v in daten.items():
                        dl[key] = dl.get(key, 0.0) + v * f
                else:
                    gr.append((daten[0] * f, daten[1]))
            if cl:
                z.append("*CLOAD\n" + "\n".join(f"{n + 1}, {d}, {_z(v)}" for (n, d), v in sorted(cl.items())))
            if dl:
                z.append("*DLOAD\n" + "\n".join(f"{e + 1}, P{sd}, {_z(v)}" for (e, sd), v in sorted(dl.items())))
            if gr:
                g = sum(b * n for b, n in gr)
                b = float(np.linalg.norm(g))
                z.append(f"*DLOAD\nEALL, GRAV, {_z(b)}, " + ", ".join(_z(c) for c in (g / b if b else (0, 0, -1))))
            if wf:
                # Feld am Ende dieses (Teil-)Schritts: wie die Lasten linear vom Feld des vorigen Schritts zum Feld dieses
                # Schritts (Vorschritt: kleiner Anteil); unveränderte Felder werden nicht noch einmal geschrieben
                F_k = wf.get(k, t_null)
                F_0 = wf.get(k - 1, t_null) if k > 1 else (F_k * VOR_ANTEIL if self.vorschritt else t_null)
                F_e = anteil(F_k, F_0)
                if not np.array_equal(F_e, t_letzt):
                    z.append("*TEMPERATURE\n" + "\n".join(
                        t_hilf + [f"{i + 1}, {_z(tb + v)}" for i, v in enumerate(F_e)]))
                    t_letzt = F_e
                if tab_teile:
                    self.temperaturen_bereich[k] = {
                        t: (float(tb + F_e[np.unique(netz.tets[netz.tet_teil == t])].min()),
                            float(tb + F_e[np.unique(netz.tets[netz.tet_teil == t])].max())) for t in tab_teile}
            elif mit_T:
                dT = np.zeros(nb)
                for r, bc in temp:
                    f = fak(bc)
                    for t in (range(nb) if r.bauteil is None else [r.bauteil]):
                        dT[t] += float(bc["value"]) * f
                if tab_teile:
                    z.append("*TEMPERATURE\n" + "\n".join(t_hilf + [f"NT{t}, {_z(T0[t] + dT[t])}" for t in reihe]))
                    self.temperaturen[k] = {t: float(T0[t] + dT[t]) for t in tab_teile}
                else:
                    z.append("*TEMPERATURE\n" + "\n".join(t_hilf + [f"NT{t}, {_z(v)}" for t, v in enumerate(dT)]))
            felder = list(a.ausgabe.knotenfelder)
            knoten = [x for x in ("U", "RF") if x == "U" or a.ausgabe.reaktionskraefte]
            if mit_T:
                knoten.append("NT")
            z.append(f"*NODE FILE{frequenz}\n" + ", ".join(knoten))
            el = [x for x in ("S", "E", "PEEQ") if x in felder]
            if "PEEQ" in el and any(b.werkstoff.verhalten == "elastisch_plastisch" for b in a.bauteile):
                el.append("SDV")                         # SDV2–7: plastische Dehnung als Tensor (frd_lesen.SDV_EP)
            if el:
                z.append(f"*EL FILE{frequenz}\n" + ", ".join(el))
            if "CONTACT" in felder:
                z.append(f"*CONTACT FILE{frequenz}\nCDIS, CSTR")
            for p in self.paare:                         # Kontaktkraft je Paar (.dat, kontakt.lese_kontaktkraefte)
                for _, name in self.haupt_flaechen.get(p.index, [(None, f"KH{p.index}")]):
                    if name not in self._aus:            # CalculiX: kein *CONTACT PRINT für abgeschaltete Paare
                        z.append(f"*CONTACT PRINT{frequenz}, SLAVE=KN{p.index}, MASTER={name}\nCF")
            for (i_p, fl), (ku, kg) in self.umgekehrt.items():
                if ku not in self._aus:
                    z.append(f"*CONTACT PRINT{frequenz}, SLAVE={ku}, MASTER={kg}\nCF")
            for b in self.schrauben:                     # Schraubenkraft: Reaktion am Vorspannknoten
                z.append(f"*NODE PRINT, NSET=N{b['name']}\nU, RF")
            if vor:
                for i, fv in enumerate(self.federn_vor):
                    z.append(f"*NODE PRINT, NSET=NFV{i}\nRF")
            if a.ausgabe.reaktionskraefte:
                for name in self.lager_gruppen() + [n for n in self._nsets if n[:2] in ("RB", "RD")]:
                    z.append(f"*NODE PRINT, NSET={name}, TOTALS=ONLY\nRF")
            for g in self.verlauf:                       # Kraft-Weg je Inkrement (.dat): Weg am Messknoten, Kraft der Fläche
                z.append(f"*NODE PRINT, NSET={g['nset']}\nU")
                if (g["kraft_nset"] and g["kraft_nset"] not in self.lager_gruppen()
                        and not (a.ausgabe.reaktionskraefte and g["kraft_nset"][:2] == "RB")):
                    z.append(f"*NODE PRINT, NSET={g['kraft_nset']}, TOTALS=ONLY\nRF")
            z.append("*END STEP")
        os.makedirs(os.path.dirname(os.path.abspath(pfad)), exist_ok=True)
        with open(pfad, "w", encoding="ascii", errors="replace", newline="\n") as f:
            f.write("\n".join(z) + "\n")
        return pfad

    def _schrauben(self, lastfall):
        """Je aktiver Schraube (PR6): Vorspannknoten (Hilfsknoten), Elementseiten des Schnitts auf einer Seite, Normale,
        Kraft im Lastfall (None = in diesem Lastfall ohne Vorspannung) und Anziehschritt."""
        from src.ui.load_case_table import bc_in_case
        out = []
        for s in self.a.schrauben:
            if not s.aktiv:
                continue
            schl = s.schluessel or s.anzeige or "Schraubenvorspannung"
            sc = self.netz.schnitte.get(schl)
            if sc is None or not len(sc["paare"]):
                raise AuftragFehler(f"„{s.anzeige or schl}“: der Vorspannschnitt fehlt im Netz.")
            paare = np.asarray(sc["paare"], np.int64)
            n = np.asarray(sc["normale"], float)
            beruehrt = sorted({int(k) for k in paare.ravel() if int(k) in self._bed})
            if beruehrt:
                raise AuftragFehler(f"„{s.anzeige or schl}“: der Vorspannschnitt in der Schaftmitte berührt ein Lager oder "
                                    f"eine vorgegebene Verschiebung ({len(beruehrt)} Knoten).\nAbhilfe: Lager nicht auf den "
                                    "Schaft legen.")
            bc = {"type": "force", "art": Art.SCHRAUBE.value, "value": s.kraft, "key": s.schluessel}
            if s.lastfall is not None:
                bc["load_case"] = s.lastfall
            if s.lastfaelle is not None:
                bc["load_cases"] = s.lastfaelle
            b_lf = bc_in_case(bc, lastfall)
            name = f"V{len(out)}"
            ref = self._hilfsknoten(self.netz.knoten[paare[:, 0]].mean(axis=0))
            self._nset(f"N{name}", [ref])
            teil = int(self.netz.tet_teil[np.nonzero(np.any(self.netz.tets == paare[0, 0], axis=1))[0][0]])
            out.append(dict(name=name, ref=ref, paare=paare, normale=n, teil=teil, schritt=int(s.anziehschritt or 1),
                            kraft=float(b_lf["value"]) if b_lf is not None else None, schluessel=s.schluessel,
                            anzeige=s.anzeige or "Schraubenvorspannung"))
        return out

    def _starrkoerper_federn(self):
        """Starrkörperbewegung vor Kontaktschluss abfangen (PR6, Doku 51 § 10.5): je Gruppe von Bauteilen (über Verbund
        verbunden), die an einem Kontakt ohne Verbund beteiligt ist und deren Lager nicht alle sechs Starrkörper-
        bewegungen sperren, weiche Federn (SPRING2) von bis zu 200 Knoten zu einem Hilfsknoten. Der Hilfsknoten ist nur
        im Vorschritt gehalten; ab Schritt 1 bewegt er sich frei mit, die Federn übertragen dann keine Kraft mehr.
        Im Vorschritt wirkt VOR_ANTEIL (1 %) der Last von Schritt 1; Gesamtsteifigkeit K = 0,01·F/(Spalt + 0,1·h): diese
        Last schiebt das Bauteil bis an den Kontakt, die erste Iteration dringt höchstens ≈ 0,1·h ein, und die Federn
        tragen höchstens 1 % der Last, wenn sie ab Schritt 1 losgelassen werden."""
        a, netz = self.a, self.netz
        nb = len(a.bauteile)
        eltern = list(range(nb))

        def wurzel(i):
            while eltern[i] != i:
                i = eltern[i]
            return i
        for k in a.kontakte:
            if k.art == "bonded":
                eltern[wurzel(k.bauteil_a)] = wurzel(k.bauteil_b)
        gruppe = np.array([wurzel(t) for t in range(nb)])
        k_teil = np.full(len(netz.knoten), -1, np.int64)
        for t in range(nb):
            k_teil[np.unique(netz.tets[netz.tet_teil == t])] = t
        zeilen = {}                                       # Gruppe → [(x, Richtung)]
        for kn, zz in self._bed.items():
            if kn < self.n0 and k_teil[kn] >= 0:
                zeilen.setdefault(gruppe[k_teil[kn]], []).extend((netz.knoten[kn], r) for r, _, _ in zz)
        for _, kn, _, nrm in self._federn:               # EX1/R8: Bettung hält nur in Flächennormale
            for k_, n_ in zip(kn, nrm):
                if k_teil[k_] >= 0:
                    zeilen.setdefault(gruppe[k_teil[k_]], []).append((netz.knoten[k_], n_))
        for g, ref, rot in self._starr:                   # Gelenk: Bezugsknoten gehalten → Fläche dort gehalten
            kn = [int(x) for x in self._nsets[g] if x < self.n0]
            if kn and ref in self._bed:
                xr = self._extra[ref - self.n0]
                zeilen.setdefault(gruppe[k_teil[kn[0]]], []).extend((xr, r) for r, _, _ in self._bed[ref])
        f1 = self.aeussere_kraefte(1)[:self.n0]
        f_alle = float(np.linalg.norm(f1, axis=1).sum())
        out = []
        for g in sorted({int(x) for x in gruppe}):
            teile = [t for t in range(nb) if gruppe[t] == g]
            paare = [p for p in self.paare if p.neben_teil in teile or p.haupt_teil in teile]
            if not paare:
                continue
            kn = np.nonzero(np.isin(k_teil, teile))[0]
            c = netz.knoten[kn].mean(axis=0)
            L = max(float(np.linalg.norm(np.ptp(netz.knoten[kn], axis=0))), 1e-9)
            z_ = zeilen.get(g, [])
            if z_:
                X = np.array([x for x, _ in z_])
                R = np.array([r for _, r in z_])
                C = np.hstack([R, np.cross(X - c, R) / L])
                ew = np.linalg.eigvalsh(C.T @ C)
                frei = int(np.sum(ew <= 1e-9 * max(float(ew.max()), 1e-30)))
            else:
                frei = 6
            if not frei:
                continue
            F = float(np.linalg.norm(f1[kn].sum(axis=0)))
            F += sum(abs(b["kraft"] or 0.0) for b in self.schrauben if b["teil"] in teile)
            F = max(F, 0.01 * f_alle, 1.0)
            spalt = max(0.0, min((p.spalt_min for p in paare if np.isfinite(p.spalt_min)), default=0.0))
            h = min(p.h_neben for p in paare)
            K = VOR_ANTEIL * F / (spalt + 0.1 * h)
            ecken = np.unique(netz.tets[np.isin(netz.tet_teil, teile), :4])
            wahl = ecken[np.linspace(0, len(ecken) - 1, min(200, len(ecken))).astype(np.int64)]
            # E10 (OP2): je Feder ein eigener Hilfsknoten (am Federknoten). Ein gemeinsamer Hilfsknoten hätte ab Schritt 1
            # zwar die Verschiebung freigegeben, Drehungen des Bauteils aber weiter gehalten (Federn zu einem Punkt ohne
            # Drehfreiheitsgrad: Moment k·Σ r²·θ); einzeln losgelassene Federn tragen danach nichts mehr.
            hilf = np.array([self._hilfsknoten(netz.knoten[int(k_)]) for k_ in wahl], dtype=np.int64)
            i = len(out)
            self._nset(f"NFV{i}", hilf)
            # KT2 (K1): sehr weiche Federn in allen Schritten (STAB_FEDER·E·h je Knoten und Richtung)
            E_g = max(float(a.bauteile[t].werkstoff.E) for t in teile)
            out.append(dict(teile=teile, frei=frei, knoten=wahl, k=K / len(wahl), K=K, hilf=hilf,
                            k_stab=STAB_FEDER * E_g * h))
            namen = ", ".join(f"„{a.bauteile[t].name}“" for t in teile)
            self.hinweise.append(f"{namen}: ohne Kontakt nicht vollständig gelagert ({frei} freie Starrkörperbewegung"
                                 f"{'en' if frei > 1 else ''}) – weiche Federn halten das Bauteil in einem Vorschritt, bis der "
                                 "Kontakt geschlossen ist; ab Schritt 1 halten nur noch sehr weiche Hilfsfedern (wie im "
                                 "Rapid-Modus) die Richtungen, die der Kontakt nicht hält. Ihre Kraft wird geprüft.")
        return out

    def _starrkoerper_pruefung(self):
        """SK1: Starrkörperprüfung vor dem Schreiben der .inp, gleich wie Rapid (src/starrkoerper.py): je
        Gruppe von Bauteilen (über Verbund verbunden) ohne Kontakt anderer Art die sechs Starrkörperbewegungen gegen alle
        Sperren (Lager-/Verschiebungszeilen, Gelenk/Fernpunkt am Bezugs- und Drehknoten, nachgiebige Fernpunkte, Bettung).
        Treibt die Last eine freie Bewegung an → AuftragFehler mit derselben Meldung wie Rapid; sonst Hinweis (Rechnung
        läuft; die unbelastete Bewegung bleibt bei 0, siehe Doku 33 SK1). Gruppen an einem Kontakt ohne Verbund: wie bisher
        (_starrkoerper_federn, Kontakt hält erst in der Rechnung). Rückgabe: Liste (Gruppe, Zahl freier Bewegungen)."""
        from src import starrkoerper as SK
        a, netz = self.a, self.netz
        nb = len(a.bauteile)
        eltern = list(range(nb))

        def wurzel(i):
            while eltern[i] != i:
                i = eltern[i]
            return i
        for k in a.kontakte:
            if k.art == "bonded":
                eltern[wurzel(k.bauteil_a)] = wurzel(k.bauteil_b)
        gruppe = np.array([wurzel(t) for t in range(nb)])
        kontakt = {t for p in getattr(self, "paare", []) for t in (p.neben_teil, p.haupt_teil)}
        k_teil = np.full(len(netz.knoten), -1, np.int64)
        for t in range(nb):
            k_teil[np.unique(netz.tets[netz.tet_teil == t])] = t
        # Hilfsknoten der Kopplungen (Gelenk/Fernpunkt/starre Kopplung/starres Bauteil): Bauteil, Ort, Verschiebung/Drehung
        hilf = {}                                         # Hilfsknoten → (Bauteil, Punkt, „ref“/„rot“)
        for g, ref, rot in self._starr:
            kn = [int(x) for x in self._nsets[g] if x < self.n0]
            if kn and k_teil[kn[0]] >= 0:
                xr = self._extra[ref - self.n0]
                hilf[ref] = (int(k_teil[kn[0]]), xr, "ref")
                hilf[rot] = (int(k_teil[kn[0]]), xr, "rot")
        n_s = max(int(getattr(self, "_n_schritte", 1) or 1), 1)
        lasten = [self.aeussere_kraefte(k) for k in range(1, n_s + 1)]
        out = []
        for g in sorted({int(x) for x in gruppe}):
            teile = [t for t in range(nb) if gruppe[t] == g]
            if any(t in kontakt for t in teile):
                continue
            kn = np.nonzero(np.isin(k_teil, teile))[0]
            if len(kn) < 3:
                continue
            X_ = netz.knoten[kn]
            c = X_.mean(axis=0)
            L = max(float(np.linalg.norm(np.ptp(X_, axis=0))), 1e-9)
            zeilen = []
            imk = np.zeros(len(netz.knoten), bool)
            imk[kn] = True
            for kk, zz in self._bed.items():
                if kk < self.n0:
                    if imk[kk]:
                        zeilen.extend(SK.zeilen6(netz.knoten[kk][None], r_[None], c, L)[0] for r_, _, _ in zz)
                elif kk in hilf and hilf[kk][0] in teile:
                    _t, xr, art = hilf[kk]
                    for r_, _, _ in zz:
                        zeilen.append(SK.zeilen6(xr[None], r_[None], c, L)[0] if art == "ref"
                                      else np.concatenate([np.zeros(3), r_]))
            for _, kf, _, nrm in self._federn:           # Bettung: nur in Flächennormale
                sel = imk[kf]
                if np.any(sel):
                    zeilen.extend(SK.zeilen6(netz.knoten[kf[sel]], nrm[sel], c, L))
            for e in self._nachgiebig:                    # Σ t_k·u = u_R (u_R über die Messfeder fest) – eine Zeile
                z6 = np.zeros(6)
                for n_, d_, cf in e["terme"]:
                    if n_ < self.n0 and imk[n_]:
                        z6 += cf * SK.modus_matrix(netz.knoten[n_][None], c, L)[0, d_]
                if np.linalg.norm(z6) > 0:
                    zeilen.append(z6 / np.linalg.norm(z6))
            Z = np.array(zeilen) if zeilen else np.zeros((0, 6))
            B, frei = SK.freie_moden(Z.T @ Z)
            if not frei:
                continue
            texte = SK.beschreibe(B, c, L, self._zylinder_achsen())
            namen = ", ".join(f"„{a.bauteile[t].name}“" for t in teile)
            treibt = False
            for f in lasten:
                Xf, ff = [X_], [f[kn]]
                M_ = np.zeros(3)
                for h_, (t_, xr, art) in hilf.items():
                    if t_ in teile and h_ < len(f) and np.any(f[h_]):
                        if art == "ref":
                            Xf.append(xr[None]); ff.append(f[h_][None])
                        else:
                            M_ += f[h_]
                Xa, fa = np.vstack(Xf), np.vstack(ff)
                w = np.concatenate([fa.sum(axis=0), (np.cross(Xa - c, fa).sum(axis=0) + M_) / L])
                a6 = np.abs(B.T @ w)
                bez = float(np.linalg.norm(fa, axis=1).sum()) + float(np.linalg.norm(M_)) / L
                if bez > 0.0 and float(np.linalg.norm(a6)) > SK.REL_ANTRIEB * bez:
                    treibt = True
                    break
            if treibt:
                raise AuftragFehler(SK.meldung_abbruch(namen, texte))
            h = SK.hinweis_unbelastet(namen, texte, stabilisiert=False)
            if h not in self.hinweise:
                self.hinweise.append(h)
            out.append(dict(teile=teile, frei=frei, basis=B, c=c, L=L, knoten=kn))
        return out

    def _moden_gleichungen(self, gruppen, gleichungen):
        """SK1: frei bewegliches, unbelastetes Bauteil (Hinweis statt Abbruch) – je freier Mode eine Gleichung „Starrkörper-
        anteil = 0“ über bis zu 200 Eckknoten (Σ g_j,n·u_n = 0, g_j,n = Starrkörperfeld der Mode j). Die Last treibt die
        Mode nicht an → Reaktion ≈ 0, Ergebnis wie Rapid (dort schwache Federn nur in dieser Mode). Ohne sie rechnete
        CalculiX die Spannungen richtig, das Bauteil drehte aber im Bild um 2,7·10⁴ mm weg (SK1, Lasche mit F_z)."""
        from src import starrkoerper as SK
        netz = self.netz
        belegt = set(self._bed)
        for k, _d, andere, _r in gleichungen:
            belegt.add(k)
            belegt.update(t[0] for t in andere if len(t) == 3)
        for e in self._nachgiebig:
            belegt.update(n_ for n_, _d, _c in e["terme"])
        for g, _ref, _rot in self._starr:
            belegt.update(int(x) for x in self._nsets[g])
        for gr in gruppen:
            B, c, L = gr["basis"], gr["c"], gr["L"]
            ecken = np.unique(netz.tets[np.isin(netz.tet_teil, gr["teile"]), :4])
            ecken = np.array([k for k in ecken if int(k) not in belegt], dtype=np.int64)
            if len(ecken) < 3 + B.shape[1]:
                continue
            wahl = ecken[np.linspace(0, len(ecken) - 1, min(200 + B.shape[1], len(ecken))).astype(np.int64)]
            abh, probe = wahl[:B.shape[1]], wahl[B.shape[1]:]
            for j in range(B.shape[1]):
                kn = np.concatenate([[abh[j]], probe])
                G = np.einsum("nia,a->ni", SK.modus_matrix(netz.knoten[kn], c, L), B[:, j])
                dd = int(np.argmax(np.abs(G[0])))
                if abs(G[0, dd]) < 1e-3 * np.abs(G).max():
                    continue
                G = G / G[0, dd]
                andere = [(int(n_), d_, float(G[i, d_])) for i, n_ in enumerate(kn) for d_ in range(3)
                          if (i, d_) != (0, dd) and abs(G[i, d_]) > 1e-12]
                gleichungen.append((int(abh[j]), dd + 1, andere, {}))
                belegt.add(int(abh[j]))

    def _zylinder_achsen(self):
        """SK1: Achsen der Zylinderlager (Name, Richtung, Punkt) für die Meldung „Drehung um die Achse von …“."""
        if getattr(self, "_zyl_achsen", None) is not None:
            return self._zyl_achsen
        out = []
        for r in self.a.randbedingungen:
            try:
                if r.typ == "support" and Art(r.art) == Art.ZYLINDER:
                    x0, ax, _rad, _s = self.netz.zylinder(r.flaechen)
                    out.append((r.anzeige, ax, x0))
            except Exception:
                pass
        self._zyl_achsen = out
        return out

    def aeussere_kraefte(self, k, anteil=1.0):
        """Äußere Knotenkräfte (Netzknoten und Hilfsknoten, (n, 3) N) im Schritt k beim Anteil `anteil` der Schrittzeit
        (Rampe vom Wert des Schritts k − 1) – zum Abzug von RF an Lagerknoten (ccx gibt als RF die innere Knotenkraft
        aus; eine Last direkt auf einem Lagerknoten ist darin nicht enthalten)."""
        netz = self.netz
        f = np.zeros((self.n0 + len(self._extra), 3))
        for r, bc, (art, daten) in self._lasten:
            fk = schritt_faktor(bc, k, self._n_schritte)
            if anteil < 1.0:
                # E10 (OP2): mit Vorschritt beginnt Schritt 1 bei VOR_ANTEIL der Last (wie fak() in schreibe), nicht bei 0
                f0 = (schritt_faktor(bc, k - 1, self._n_schritte) if k > 1
                      else (fk * VOR_ANTEIL if getattr(self, "vorschritt", 0) else 0.0))
                fk = f0 + (fk - f0) * anteil
            if fk == 0.0:
                continue
            if art == "cload":
                for (n, d), v in daten.items():
                    f[n, d - 1] += v * fk
            elif art == "dload":
                ks = list(daten)
                f[:self.n0] += fk * netz.druck_kraefte([e for e, _ in ks], [s for _, s in ks], [daten[x] for x in ks])
            else:
                rho = np.array([b.werkstoff.rho * 1e-9 for b in self.a.bauteile])[netz.tet_teil]
                f[:self.n0] += fk * netz.volumen_kraefte(rho[:, None] * (daten[0] * np.asarray(daten[1]))[None, :])
        return f

    def _verlauf_gruppen(self, bcs):
        """Kraft-Weg je Inkrement (PR4): je Last und vorgegebener Verschiebung ein Messknoten (Flächenknoten nächst dem
        Flächenschwerpunkt, Weg U in der .dat); bei vorgegebener Verschiebung zusätzlich die Summe RF der Fläche (Kraft).
        Die Kraft einer Last folgt aus Wert × Lastfaktor (rechnung.py)."""
        self.verlauf = []
        if not self.a.ausgabe.verlauf:
            return
        for r, bc in bcs:
            if bc is None or r.typ not in ("force", "displacement") or not r.flaechen:
                continue
            kn = self.netz.knoten_von(r.flaechen)
            c = self.netz.schwerpunkt(r.flaechen)
            m = int(kn[np.argmin(np.linalg.norm(self.netz.knoten[kn] - c, axis=1))])
            name = f"W{len(self.verlauf)}"
            self._nset(name, [m])
            kraft = "F" + "_".join(map(str, sorted(r.flaechen))) if r.typ == "displacement" else None
            i = self._starr_index(r.flaechen)
            if kraft and i is not None:                  # UA6: starres Bauteil – Kraft am Bezugsknoten
                kraft = f"RB{i}"
            # EX2 (N172): Flächenschwerpunkt als Angriffspunkt der Kraft – Momentenbilanz um den Ursprung (aufgebrachtes_moment)
            self.verlauf.append(dict(schluessel=r.schluessel, anzeige=r.anzeige, art=r.art, typ=r.typ, nset=name,
                                     knoten=m, kraft_nset=kraft, bc=bc, ort=[float(x) for x in c]))

    def starre_gruppe(self, name):
        """Knoten der Fläche einer starren Kopplung (zum Namen RB<i>/RD<i>)."""
        g, _, _ = self._starr[int(name[2:])]
        return self._nsets[g]

    def lager_gruppen(self):
        """Knotengruppen der gesperrten Lager (Summe der Reaktionskräfte in der .dat zur Kontrolle)."""
        out = []
        for r in self.a.aktive_randbedingungen():
            if r.typ == "support" and Art(r.art) in (LAGER_FEST | {Art.GLEITEND, Art.ZYLINDER}):
                g = "F" + "_".join(map(str, sorted(r.flaechen)))
                if g in self._nsets and g not in out:
                    out.append(g)
        return out


def schreibe_inp(auftrag, netz, ordner, lastfall=1, job=None):
    """Bequemer Aufruf: Datei <ordner>/<job>.inp für einen Lastfall. Rückgabe: (Pfad, Jobname)."""
    job = job or f"lf{int(lastfall)}"
    pfad = os.path.join(ordner, job + ".inp")
    InpSchreiber(auftrag, netz).schreibe(pfad, lastfall)
    return pfad, job
