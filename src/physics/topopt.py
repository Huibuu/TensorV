"""
Topologieoptimierung auf dem Voxelnetz (ab v3.13.0, Roadmap I1.7, dokumentation/39_topologieoptimierung.md).

Verfahren (SIMP, „Solid Isotropic Material with Penalization“, Standardverfahren der Literatur – Bendsøe/Sigmund):
  * Entwurfsgröße x je Voxel (0…1), physikalische Dichte ρ = H x / ΣH (Dichtefilter, Radius FILTER_RADIUS Voxel,
    lineare Gewichte – verhindert Schachbrettmuster und netzabhängige Streben)
  * Steifigkeit E(ρ) = E_MIN·E0 + ρ^p·(1 − E_MIN)·E0 (p = 3) – im Solver als Werkstoffklassen je Dichtestufe
    (WarpSolver(elem_density=…), TOPO_LEVELS Stufen), also derselbe Rechenweg wie jede Rechnung im Programm
  * Ziel „Steifigkeit“: Summe der Nachgiebigkeiten c = Σ fᵀu aller Lastfälle minimal bei vorgegebenem Volumenanteil
  * Ziel „Spannung“ (ab v3.14.0): kleinstes Zielvolumen, dessen steifste Form in der Kontrollrechnung Von-Mises ≤ σ_zul
    in allen Lastfällen einhält (außerhalb der Lager-/Lastzonen) – Bisektion über das Volumen (optimize_stress)
  * Lastfälle (ab v3.14.0): Lager in allen Fällen, jede Last in ihrem Fall; je Iteration eine Rechnung je Fall
  * Kontrollrechnung (ab v3.14.0, verify): fertige Form neu voxelisiert (Randzellen an der Formoberfläche) und je
    Lastfall normal gerechnet – Von-Mises und Verschiebung auf der Form
  * Empfindlichkeit ∂c/∂ρ_e = −p ρ_e^(p−1) (1 − E_MIN) u_eᵀ K0_e u_e (K0_e: volle Elementmatrix, Randzellen mit ihrer
    eigenen Matrix), über den Filter auf x zurückgerechnet; Volumen je Voxel mit dem Füllgrad der Randzellen
  * Aktualisierung: Optimalitätskriterium (OC) mit Schrittweite MOVE, Lagrange-Multiplikator per Bisektion
  * fest auf Material (nicht Teil des Entwurfs): Voxel bis FIX_DISTANCE Voxel an Flächen mit Lagern und Lasten
  * Ende: größte Änderung von x < TOL oder MAX_ITER Iterationen
  * Fertigungsbedingungen (ab v4.2.15, Fertigung): Entformung in einer oder zwei Richtungen (kumulatives Maximum entlang
    der Gitterlinien, mit Projektion), Symmetrie, Extrusion
  * Wandstärken (ab v4.2.15): garantierte Mindestbreite (Keime mit der Kugel gedehnt, exakter Abschluss) und
    Maximalbreite (lokale Volumenbedingung, dann MMA statt OC); Nachweis am Ergebnis (wandstaerke_pruefen)
Nicht unterstützt (Meldung): Baugruppen mit Kontakt, Schwerkraft, Schraubenvorspannung, vorgegebene Verschiebungen.
"""
import time

import numpy as np

from src.bc_arten import (Art, LAGER_GELENK, VERSCHIEBUNGSARTEN, SchrittFehler, art_von_bc,   # A2/M1: Abfragen über die Kennung
                          schrittzahl, rechenart)
try:
    from src.physics.solver import TOPO_LEVELS, TOPO_PENALTY, TOPO_EMIN, points_distance_to_mesh
except ImportError:
    from physics.solver import TOPO_LEVELS, TOPO_PENALTY, TOPO_EMIN, points_distance_to_mesh

FILTER_RADIUS = 1.5      # Voxel (kleinster Filterradius; Standard ohne Angabe einer Strebenbreite)
MIN_STRUT_VOXELS = 3.0   # Voxel: unter dieser Strebenbreite wirkt der Mindestradius (Hinweis an den Nutzer)
MOVE = 0.2
TOL = 0.01
MAX_ITER = 80
SMOOTH_ITER = 10         # Taubin-Glättung der Isofläche (smooth_surface)
SMOOTH_BAND = 0.1
GRAU_LO, GRAU_HI = 0.1, 0.9   # Grauanteil (Verlauf): Entwurfszellen mit Dichte dazwischen
STALL = 1e-3             # relative Änderung der Nachgiebigkeit über STALL_ITER Iterationen
STALL_ITER = 5
SEARCH_START = 0.4       # Zielart Spannung: erstes Zielvolumen der Bisektion …
SEARCH_MIN, SEARCH_MAX = 0.05, 0.95
SEARCH_STEPS = 6         # … höchstens so viele Optimierungsläufe …
SEARCH_TOL = 0.05        # … bis „eingehalten“ und „überschritten“ höchstens 5 %-Punkte auseinander liegen
FIX_DISTANCE = 1.0       # Voxel (Zellmittelpunkt bis Lager-/Lastfläche)
STRESS_EXCLUDE = 3.0     # Voxel: Spannungsnachweis der Kontrollrechnung erst ab diesem Abstand zu Lager-/Lastflächen
                         # (Einspannkanten: Spannung theoretisch unendlich, wächst mit jeder Netzverfeinerung)


PROJ_BETA0 = 1.0         # Projektion (Entformung, Wandstärken): Steilheit am Anfang, verdoppelt …
PROJ_BETA_MAX = {"schwelle": 32.0, "mindest": 32.0}    # … bis hierher (Schwelle 0,5; Mindestbreite: Keime und Form)
PROJ_BETA_KEIM = 8.0     # Mindestbreite: Schwelle der Keime höchstens so steil (steiler rasten sie ein und die Form reißt)
DIL_EINZEL = 0.7         # Mindestbreite: ein einzelner Keim in der Kugel ergibt mindestens diesen Wert (p-Mittel)
PROJ_STEP = {"schwelle": 15, "mindest": 25}   # … bei Stillstand, spätestens alle so viele Iterationen (Entformung:
                         # 15 statt 25 spart 14–23 % der Iterationen bei gleicher Güte, Doku 33)
PROJ_MAX_ITER = 300
MAXB_P = 12              # Maximalbreite: p-Norm der lokalen Bedingungen (mit Skalierung auf das echte Maximum)
MMA_F0 = 10.0            # MMA: Skalierung der Nachgiebigkeit (bezogen auf die erste Iteration)
MMA_VTOL = 0.005         # MMA: Volumen höchstens so weit (relativ) unter dem Ziel
MMA_C = 1000.0           # MMA: Strafe der Hilfsgrößen y (verletzte Bedingungen im Teilproblem)
MAXB_TOL = 0.01          # Maximalbreite: zulässige Überschreitung der zusammengefassten Bedingung am Ende
ACHS_TOL = 1.0          # Grad: Entformungsrichtung / Extrusion / Symmetrie-Normale höchstens so weit von einer Gitterachse
ACHSEN = "XYZ"
UEBERHANG_STD = 45.0    # Grad (ab v5.3.5, TO4): steilster Überhang ohne Stütze, gemessen von der Druckplatte aus


class TopoptAbbruch(Exception):
    pass


def gitter_achse(d, tol_deg=ACHS_TOL):
    """Richtung d (im Gitter, also im Rahmen R von F21) → (Achse 0…2, Vorzeichen ±1, Winkel in Grad zur Achse).
    Weicht d mehr als tol_deg von jeder Gitterachse ab: ValueError mit Hinweis auf die Gitterausrichtung – die Bedingungen
    wirken entlang der Gitterlinien, eine schräge Richtung ließe Hinterschnitte von Voxelgröße stehen (Doku 39)."""
    d = np.asarray(d, dtype=np.float64).ravel()
    n = float(np.linalg.norm(d))
    if d.size != 3 or n < 1e-12:
        raise ValueError("Richtung: drei Komponenten, nicht null")
    d = d / n
    a = int(np.argmax(np.abs(d)))
    ang = float(np.degrees(np.arccos(min(1.0, abs(d[a])))))
    if ang > tol_deg:
        raise ValueError(f"Richtung ({d[0]:.3f}, {d[1]:.3f}, {d[2]:.3f}) liegt {ang:.1f}° neben der Gitterachse "
                         f"{ACHSEN[a]} – Gitter an einer Fläche senkrecht zur Richtung ausrichten (Gitterausrichtung, "
                         f"Gruppe Netz), dann liegt sie gitterparallel.")
    return a, (1 if d[a] > 0 else -1), ang


def gitter_index(voxel_mesh):
    """Gitterindex (i, j, k) je Voxel und Gittergröße – wie in density_surface."""
    try:
        from src.physics.solver import get_voxel_spacing
    except ImportError:
        from physics.solver import get_voxel_spacing
    h = np.asarray(get_voxel_spacing(voxel_mesh), dtype=np.float64)
    o = np.asarray(voxel_mesh.points, dtype=np.float64).min(axis=0)
    c = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    ijk = np.rint((c - o) / h - 0.5).astype(np.int64)
    return ijk, ijk.max(axis=0) + 1


class Fertigung:
    """Fertigungsbedingungen als Projektion ρ = P(ρ̃) der gefilterten Dichte ρ̃ = H x (ab v4.2.15, PT2, Doku 39):
      * Symmetrie (Ebene ⊥ Gitterachse durch die Mitte des Bauraums): ρ = ½(ρ̃ + ρ̃_Spiegel), je Ebene nacheinander
      * Extrusion (konstanter Querschnitt entlang einer Gitterachse): ρ = Mittel von ρ̃ über die Gitterlinie
      * Entformung, eine Richtung (Form zieht in +d): ρ_i = max ρ̃_j über alle j der Gitterlinie mit s_j ≥ s_i –
        kumulatives Maximum gegen d; die Dichte nimmt entlang +d nie zu, jede Leerzelle ist von +d her erreichbar
      * Entformung, zwei Richtungen (±d, Teilungsfläche je Gitterlinie frei): ρ = min(kumulatives Maximum von unten,
        kumulatives Maximum von oben) – kleinste eingipflige Hülle von ρ̃, keine Leerzelle zwischen zwei Materialzellen
    Lineare Teile zuerst, Entformung zuletzt (das kumulative Maximum erhält Symmetrie und Extrusion; P ist monoton, die
    Bisektion des OC-Schritts bleibt gültig). Ableitung: lineare Teile exakt, Maximum über die Stelle des Maximums
    (Subgradient). Feste Zellen (Lager/Lasten) werden vorher mit Symmetrie und Extrusion abgeschlossen (fix_eff) und
    gehen mit ρ̃ = 1 in P ein; Gitterlinien laufen über Lücken des Bauraums hinweg (Lücke = Leerraum).
    Ab v5.3.5 (TO4, Doku 39):
      * Muster (lineare Teile wie die Extrusion, Mittel über Zellgruppen): Drehmuster (n-fach um eine Gitterachse durch die
        Bauraummitte – Gruppe = Zellen, die nach Drehung in den ersten Sektor auf dieselbe Zelle fallen) und lineares
        Muster (n gleiche Abschnitte entlang einer Gitterachse – Gruppe = gleiche Lage im Abschnitt)
      * 3D-Druck ohne Stützen (Druckrichtung d = Aufbaurichtung, Überhang α von der Platte aus): Schicht für Schicht von
        der Platte aus ρ_i = min(ρ̃_i, max ρ_j über die tragenden Zellen der Schicht darunter – Abstand quer höchstens
        Schichthöhe / tan α). Getragen sind die unterste Schicht, Zellen ohne Bauraum darunter (Bauraumrand = gegebene
        Geometrie) und feste Zellen (Lager/Lasten). Wie bei der Entformung ist ρ_i ein ρ̃_j (Quelle merken, Subgradient)."""

    def __init__(self, voxel_mesh, entformung=None, zweiseitig=False, symmetrie=(), extrusion=None, druck=None,
                 ueberhang=UEBERHANG_STD, drehung=None, muster=None):
        self.ijk, self.n = gitter_index(voxel_mesh)
        self.m = len(self.ijk)
        self.lin = np.ravel_multi_index(tuple(self.ijk.T), tuple(self.n))
        self.ent = None if entformung is None else gitter_achse(entformung)[:2]
        self.zweiseitig = bool(zweiseitig)
        self.sym = sorted(set(int(a) for a in symmetrie))
        self.ext = None if extrusion is None else gitter_achse(extrusion)[0]
        self.druck = None if druck is None else gitter_achse(druck)[:2]
        self.ueberhang = float(ueberhang)
        self.dreh = None if drehung is None else (gitter_achse(drehung[0])[0], int(drehung[1]))
        self.must = None if muster is None else (gitter_achse(muster[0])[0], int(muster[1]))
        if self.ent is not None and not self.zweiseitig and self.ent[0] in self.sym:
            raise ValueError(f"Symmetrieebene senkrecht zur Entformungsrichtung {ACHSEN[self.ent[0]]} geht nur mit zwei "
                             f"Richtungen (Teilungsebene) – mit einer Richtung widersprechen sich beide")
        if self.dreh is not None and self.ext is not None and self.ext != self.dreh[0]:
            raise ValueError(f"Extrusion entlang {ACHSEN[self.ext]} und Drehmuster um {ACHSEN[self.dreh[0]]} "
                             f"widersprechen sich – Extrusion entlang der Drehachse wählen")
        if self.druck is not None:
            a_ = self.druck[0]
            if self.ent is not None:
                raise ValueError("3D-Druck ohne Stützen und Entformung schließen sich aus – eines von beiden wählen")
            if not 10.0 <= self.ueberhang <= 89.0:
                raise ValueError(f"Überhangwinkel {self.ueberhang:g}°: zwischen 10° und 89° (von der Druckplatte aus)")
            if a_ in self.sym:
                raise ValueError(f"Symmetrieebene quer zur Druckrichtung {ACHSEN[a_]} widerspricht dem Drucken ohne "
                                 f"Stützen (oben wäre das Spiegelbild von unten) – andere Ebene wählen")
            if self.dreh is not None and self.dreh[0] != a_:
                raise ValueError(f"Drehmuster um {ACHSEN[self.dreh[0]]} widerspricht dem Drucken ohne Stützen in "
                                 f"{ACHSEN[a_]} – Drehachse = Druckrichtung wählen")
            if self.must is not None and self.must[0] == a_:
                raise ValueError(f"Lineares Muster entlang der Druckrichtung {ACHSEN[a_]} geht nicht mit Drucken ohne "
                                 f"Stützen – Muster quer zur Druckrichtung wählen")
        self._mir = []
        for a in self.sym:                                  # Spiegelzelle je Ebene (−1: Bauraum nicht symmetrisch)
            lo, hi = self.ijk[:, a].min(), self.ijk[:, a].max()
            q = self.ijk.copy()
            q[:, a] = lo + hi - q[:, a]
            self._mir.append(self._finde(q))
        self._kl = []                                       # Zellgruppen (Gruppe je Zelle, Zellen je Gruppe)
        if self.ext is not None:                            # Linie je Zelle (Index der Linie, Zellen je Linie)
            q = self.ijk.copy()
            q[:, self.ext] = 0
            _, self._line, self._cnt = np.unique(np.ravel_multi_index(tuple(q.T), tuple(self.n)), return_inverse=True,
                                                 return_counts=True)
            self._kl.append((self._line, self._cnt))
        self.ohne_partner = 0
        if self.dreh is not None or self.druck is not None:
            try:
                from src.physics.solver import get_voxel_spacing
            except ImportError:
                from physics.solver import get_voxel_spacing
            hv = np.broadcast_to(np.asarray(get_voxel_spacing(voxel_mesh), dtype=np.float64), (3,))
        if self.dreh is not None:
            a, nz = self.dreh
            if not 2 <= nz <= 360:
                raise ValueError(f"Drehmuster: Anzahl {nz} – zwischen 2 und 360")
            b, c_ = [k for k in range(3) if k != a]
            P = (self.ijk + 0.5) * hv
            mid = 0.5 * (P.min(axis=0) + P.max(axis=0))
            u, v = P[:, b] - mid[b], P[:, c_] - mid[c_]
            r, th0 = np.hypot(u, v), np.mod(np.arctan2(v, u), 2 * np.pi / nz)   # in den ersten Sektor gedreht
            q = self.ijk.copy()
            q[:, b] = np.rint((mid[b] + r * np.cos(th0)) / hv[b] - 0.5)
            q[:, c_] = np.rint((mid[c_] + r * np.sin(th0)) / hv[c_] - 0.5)
            rep = self._finde(q)
            ohne = rep < 0                                  # gedrehte Lage außerhalb des Bauraums: eigene Gruppe
            rep[ohne] = np.flatnonzero(ohne)
            _, g_, cnt_ = np.unique(rep, return_inverse=True, return_counts=True)
            self._kl.append((g_, cnt_))
            self.ohne_partner += int(np.sum(cnt_[g_] < max(2, nz // 2)))
        if self.must is not None:
            a, nz = self.must
            lo, hi = self.ijk[:, a].min(), self.ijk[:, a].max()
            per = int(round((hi - lo + 1) / max(nz, 1)))
            if nz < 2 or per < 2:
                raise ValueError(f"Lineares Muster: {nz} Abschnitte entlang {ACHSEN[a]} – mindestens 2 Abschnitte zu je "
                                 f"mindestens 2 Voxeln (Bauraum {hi - lo + 1} Voxel lang)")
            q = self.ijk.copy()
            q[:, a] = (q[:, a] - lo) % per
            _, g_, cnt_ = np.unique(np.ravel_multi_index(tuple(q.T), tuple(self.n)), return_inverse=True,
                                    return_counts=True)
            self._kl.append((g_, cnt_))
        if self.druck is not None:                          # Nachbarn in der Schicht darunter (Abstand ≤ Schichthöhe/tan α)
            a = self.druck[0]
            b, c_ = [k for k in range(3) if k != a]
            reich = hv[a] / np.tan(np.radians(self.ueberhang))
            rb, rc = int(np.floor(reich / hv[b] + 1e-9)), int(np.floor(reich / hv[c_] + 1e-9))
            self._offs = [(i_, j_) for i_ in range(-rb, rb + 1) for j_ in range(-rc, rc + 1)
                          if (i_ * hv[b]) ** 2 + (j_ * hv[c_]) ** 2 <= reich ** 2 * (1 + 1e-9)]
            D = np.zeros(int(np.prod(self.n)), dtype=bool)
            D[self.lin] = True
            T = self._schichten(D.reshape(tuple(self.n)))
            frei = np.zeros_like(T)
            frei[0] = True                                  # unterste Schicht liegt auf der Platte
            for k in range(1, T.shape[0]):
                frei[k] = ~np.any(self._unten(T[k - 1], False), axis=0)   # kein Bauraum darunter: Rand des Bauraums
            self._frei0 = self._zurueck(frei).ravel()[self.lin]
            self._frei = self._frei0.copy()
        self._src = None

    def _schichten(self, V):
        """Gitterfeld so drehen, dass Achse 0 die Aufbaurichtung ist (Schicht 0 auf der Platte)."""
        a, s = self.druck
        V = np.moveaxis(V, a, 0)
        return np.flip(V, axis=0) if s < 0 else V

    def _zurueck(self, V):
        a, s = self.druck
        if s < 0:
            V = np.flip(V, axis=0)
        return np.moveaxis(V, 0, a)

    def _unten(self, L, fuell):
        """Schicht L (2D) je Nachbarversatz verschoben: Wert der tragenden Zelle (i+di, j+dj); außerhalb fuell."""
        out = np.full((len(self._offs),) + L.shape, fuell, dtype=L.dtype)
        n0, n1 = L.shape
        for t, (di, dj) in enumerate(self._offs):
            out[t, max(0, -di):n0 - max(0, di), max(0, -dj):n1 - max(0, dj)] = \
                L[max(0, di):n0 - max(0, -di), max(0, dj):n1 - max(0, -dj)]
        return out

    def _druckfilter(self, r, quelle):
        N = int(np.prod(self.n))
        V = np.zeros(N)
        V[self.lin] = r
        F = np.zeros(N, dtype=bool)
        F[self.lin[self._frei]] = True
        V, F = self._schichten(V.reshape(tuple(self.n))), self._schichten(F.reshape(tuple(self.n)))
        I = self._schichten(np.arange(N).reshape(tuple(self.n)))
        X, S = V.copy(), I.copy()
        for k in range(1, V.shape[0]):
            W = self._unten(X[k - 1], -1.0)
            t = np.argmax(W, axis=0)
            best = np.take_along_axis(W, t[None], axis=0)[0]
            eigen = (V[k] <= best) | F[k]
            X[k] = np.where(eigen, V[k], best)
            if quelle:
                Ws = self._unten(S[k - 1], -1)
                S[k] = np.where(eigen, I[k], np.take_along_axis(Ws, t[None], axis=0)[0])
        if quelle:
            G = np.full(N + 1, -1, dtype=np.int64)          # Quelle außerhalb des Bauraums (−1, Index N): keine Ableitung
            G[self.lin] = np.arange(self.m)
            src = self._zurueck(S).ravel()[self.lin]
            self._src = G[np.where(src < 0, N, src)]
        return self._zurueck(X).ravel()[self.lin]

    def ueberhang_anteil(self, rho, level=0.5):
        """Anteil der Materialzellen (ρ ≥ level) ohne tragende Materialzelle darunter (nicht auf der Platte, nicht am
        Bauraumrand, nicht fest) – Nachweis für Drucken ohne Stützen; ohne Druckrichtung 0."""
        if self.druck is None:
            return 0.0
        N = int(np.prod(self.n))
        M = np.zeros(N, dtype=bool)
        M[self.lin] = np.asarray(rho) >= level
        F = np.zeros(N, dtype=bool)
        F[self.lin[self._frei]] = True
        M, F = self._schichten(M.reshape(tuple(self.n))), self._schichten(F.reshape(tuple(self.n)))
        bad = 0
        for k in range(1, M.shape[0]):
            bad += int(np.sum(M[k] & ~F[k] & ~np.any(self._unten(M[k - 1], False), axis=0)))
        return bad / max(1, int(M.sum()))

    def ueberhang_entfernen(self, rho, level=0.5):
        """Materialzellen ohne tragende Zelle darunter von unten nach oben auf ρ = 0 setzen (ein Durchgang erfasst auch Zellen,
        die erst durch das Entfernen ihre Stütze verlieren). Gebraucht, wenn nach der Optimierung Zellen entfernt wurden (lose
        Teile, TN1/T02: diagonal tragende Zellen) – sonst bleibt ein kleiner Überhang. Rückgabe (ρ, Zahl entfernter Zellen)."""
        rho = np.asarray(rho, dtype=np.float64).copy()
        if self.druck is None:
            return rho, 0
        N = int(np.prod(self.n))
        R = np.zeros(N)
        R[self.lin] = rho
        M = np.zeros(N, dtype=bool)
        M[self.lin] = rho >= level
        F = np.zeros(N, dtype=bool)
        F[self.lin[self._frei]] = True
        M, F = self._schichten(M.reshape(tuple(self.n))), self._schichten(F.reshape(tuple(self.n)))
        weg = np.zeros_like(M)
        for k in range(1, M.shape[0]):
            weg[k] = M[k] & ~F[k] & ~np.any(self._unten(M[k - 1], False), axis=0)
            M[k] &= ~weg[k]
        weg = self._zurueck(weg).ravel()[self.lin]
        rho[weg] = 0.0
        return rho, int(weg.sum())

    def musterabweichung(self, rho):
        """Größte Abweichung von ρ vom Mittel seiner Gruppe über alle Muster (Drehmuster, lineares Muster)."""
        rho = np.asarray(rho, dtype=np.float64)
        kl = self._kl[1:] if self.ext is not None else self._kl
        return max((float(np.max(np.abs(rho - (np.bincount(g_, weights=rho) / c_)[g_]))) for g_, c_ in kl),
                   default=0.0)

    @property
    def nichtlinear(self):
        """Entformung oder Drucken ohne Stützen (Maximum/Minimum, braucht die Projektion gegen Grau)."""
        return self.ent is not None or self.druck is not None

    def _finde(self, q):
        ok = np.all((q >= 0) & (q < self.n), axis=1)
        G = np.full(int(np.prod(self.n)), -1, dtype=np.int64)
        G[self.lin] = np.arange(self.m)
        out = np.full(self.m, -1, dtype=np.int64)
        out[ok] = G[np.ravel_multi_index(tuple(q[ok].T), tuple(self.n))]
        return out

    @property
    def aktiv(self):
        return (self.ent is not None or bool(self.sym) or self.ext is not None or self.druck is not None
                or self.dreh is not None or self.must is not None)

    def beschreibung(self):
        t = []
        if self.ent is not None:
            a, s = self.ent
            t.append(f"Entformung {'±' if self.zweiseitig else ('+' if s > 0 else '−')}{ACHSEN[a]}"
                     + (" (zwei Richtungen, Teilungsfläche frei)" if self.zweiseitig else " (eine Richtung)"))
        if self.sym:
            t.append("Symmetrie " + ", ".join(f"Ebene ⊥ {ACHSEN[a]}" for a in self.sym))
        if self.ext is not None:
            t.append(f"Extrusion entlang {ACHSEN[self.ext]}")
        if self.dreh is not None:
            t.append(f"Drehmuster {self.dreh[1]}-fach um {ACHSEN[self.dreh[0]]}")
        if self.must is not None:
            t.append(f"lineares Muster {self.must[1]}× entlang {ACHSEN[self.must[0]]}")
        if self.druck is not None:
            a, s = self.druck
            t.append(f"3D-Druck ohne Stützen, Aufbau in {'+' if s > 0 else '−'}{ACHSEN[a]}, Überhang ≥ {self.ueberhang:g}°")
        return "; ".join(t)

    def unsymmetrisch(self):
        """Zellen ohne Spiegelzelle (Bauraum selbst nicht symmetrisch) – dort wirkt die Symmetrie nicht."""
        return int(sum(int(np.sum(m_ < 0)) for m_ in self._mir))

    def fix_abschluss(self, fix):
        """Feste Zellen mit Symmetrie und Extrusion abschließen: gespiegelte Lagerzone und ganze Gitterlinie bleiben
        Material (sonst widerspräche ρ = 1 an fix der Bedingung)."""
        f = np.asarray(fix, dtype=bool).copy()
        while True:
            g = f.copy()
            for m_ in self._mir:
                ok = m_ >= 0
                g[m_[ok]] |= f[ok]
            for g_, _ in self._kl:                          # Extrusion und Muster: ganze Gruppe
                g |= np.bincount(g_, weights=g.astype(float))[g_] > 0
            if self.ent is not None:                        # was das kumulative Maximum aus festen Zellen erzwingt
                g |= self.anwenden(g.astype(np.float64)) > 0.5
                self._src = None
            if np.array_equal(g, f):
                if self.druck is not None:                  # feste Zellen gelten als getragen (Lager/Lasten bleiben)
                    self._frei = self._frei0 | f
                return f
            f = g

    def _linear(self, r, transponiert=False):
        ops = [("sym", m_) for m_ in self._mir] + [("kl", k_) for k_ in self._kl]
        for kind, m_ in (reversed(ops) if transponiert else ops):    # alle Teile symmetrisch → Jᵀ = J je Teil
            if kind == "sym":
                ok = m_ >= 0
                q = r.copy()
                q[ok] = 0.5 * (r[ok] + r[m_[ok]])
                r = q
            else:
                g_, c_ = m_
                r = (np.bincount(g_, weights=r) / c_)[g_]
        return r

    def _cummax(self, V, a, von_oben):
        """Kumulatives Maximum entlang Achse a (von_oben: vom Ende +a her) und Quelle (flacher Index) je Zelle."""
        if von_oben:
            V = np.flip(V, axis=a)
        M = np.maximum.accumulate(V, axis=a)
        shape = [1, 1, 1]
        shape[a] = V.shape[a]
        pos = np.broadcast_to(np.arange(V.shape[a]).reshape(shape), V.shape)
        rec = np.where(V >= M, pos, -1)                     # Rekordstellen: dort ist V = laufendes Maximum
        src = np.maximum.accumulate(rec, axis=a)
        if von_oben:
            M, src = np.flip(M, axis=a), V.shape[a] - 1 - np.flip(src, axis=a)
        idx = np.indices(V.shape)
        idx[a] = src
        return M, np.ravel_multi_index(tuple(idx), V.shape)

    def anwenden(self, rt, quelle=True):
        """ρ = P(ρ̃) (merkt sich die Stellen der Maxima für ableitung; quelle=False: nur der Wert – schneller, für die
        Bisektion des OC-Schritts)."""
        r = self._linear(np.asarray(rt, dtype=np.float64))
        self._src = None
        if self.druck is not None:
            return self._druckfilter(r, quelle)
        if self.ent is None:
            return r
        a, s = self.ent
        V = np.full(int(np.prod(self.n)), -np.inf)
        V[self.lin] = r
        V = V.reshape(tuple(self.n))
        if not quelle:
            def cm(V_, oben):
                if oben:
                    return np.flip(np.maximum.accumulate(np.flip(V_, axis=a), axis=a), axis=a)
                return np.maximum.accumulate(V_, axis=a)
            M = np.minimum(cm(V, False), cm(V, True)) if self.zweiseitig else cm(V, s > 0)
            return M.ravel()[self.lin]
        if self.zweiseitig:
            A, sa = self._cummax(V, a, False)
            B, sb = self._cummax(V, a, True)
            M, src = np.where(A <= B, A, B), np.where(A <= B, sa, sb)
        else:
            M, src = self._cummax(V, a, s > 0)              # Form zieht in +d: Maximum über alles oberhalb (+d)
        G = np.full(int(np.prod(self.n)), -1, dtype=np.int64)
        G[self.lin] = np.arange(self.m)
        self._src = G[src.ravel()[self.lin]]
        return M.ravel()[self.lin]

    def ableitung(self, g):
        """Jᵀ g (zum letzten anwenden): Maximum gibt die Empfindlichkeit an seine Quellzelle weiter."""
        g = np.asarray(g, dtype=np.float64)
        if self._src is not None:
            ok = self._src >= 0                             # Quelle außerhalb des Bauraums (nur Drucken): keine
            g = np.bincount(self._src[ok], weights=g[ok], minlength=self.m)
        return self._linear(g, transponiert=True)

    def hinterschnitte(self, rho, level=0.5):
        """Leerzellen (ρ < level), die die Form nicht erreicht: eine Richtung – Material weiter in +d auf derselben
        Gitterlinie; zwei Richtungen – Material auf beiden Seiten. Ohne Entformung 0."""
        if self.ent is None:
            return 0
        return hinterschnitte(self.ijk, self.n, rho, self.ent[0], self.ent[1], self.zweiseitig, level)

    def symmetrieabweichung(self, rho):
        """Größte Abweichung |ρ − ρ_Spiegel| über alle Ebenen (Zellen mit Spiegelzelle)."""
        rho = np.asarray(rho, dtype=np.float64)
        return max((float(np.max(np.abs(rho[m_ >= 0] - rho[m_[m_ >= 0]]))) for m_ in self._mir), default=0.0)

    def extrusionsabweichung(self, rho):
        """Größte Abweichung von ρ vom Mittel der Gitterlinie entlang der Extrusionsrichtung."""
        if self.ext is None:
            return 0.0
        rho = np.asarray(rho, dtype=np.float64)
        return float(np.max(np.abs(rho - (np.bincount(self._line, weights=rho) / self._cnt)[self._line])))


def hinterschnitte(ijk, n, rho, achse, vorzeichen=1, zweiseitig=False, level=0.5):
    """Zählt unerreichbare Leerzellen (siehe Fertigung.hinterschnitte) auf dem Gitter."""
    S = np.zeros(tuple(n), dtype=bool)
    E = np.zeros(tuple(n), dtype=bool)
    S[tuple(ijk.T)] = np.asarray(rho) >= level
    E[tuple(ijk.T)] = True
    oben = np.flip(np.logical_or.accumulate(np.flip(S, axis=achse), axis=achse), axis=achse)   # Material bei s ≥ s_i
    unten = np.logical_or.accumulate(S, axis=achse)                                          # Material bei s ≤ s_i
    if vorzeichen < 0:
        oben, unten = unten, oben
    leer = E & ~S
    bad = leer & oben & unten if zweiseitig else leer & oben
    return int(bad.sum())


ROLLE_OPT, ROLLE_FEST, ROLLE_SPERR = "optimieren", "fest", "sperr"   # Rolle je Bauteil (TO2, ab v5.3.3)
ROLLEN = (ROLLE_OPT, ROLLE_FEST, ROLLE_SPERR)
ZELLE_OPT, ZELLE_FEST, ZELLE_LEER = 0, 1, 2          # Rolle je Zelle in optimize(rolle=…)
KONTAKT_VERBUND = "bonded"                           # = contact.BONDED (ohne Warp-Import)


def rollen_von(baugruppe, n_teile):
    """Rollen je Bauteil aus projekt["topologie_baugruppe"] (fehlt/zu kurz → „optimieren“, Altprojekte wie bisher)."""
    r = list((baugruppe or {}).get("rollen") or [])
    r = [x if x in ROLLEN else ROLLE_OPT for x in r[:n_teile]]
    return r + [ROLLE_OPT] * (n_teile - len(r))


def check_supported(bcs, contacts, rollen=None):
    """Fehlermeldung (Text) oder None. Baugruppen (TO2, ab v5.3.3): nur Kontakt „Verbund“; rollen je Bauteil
    (optimieren/fest/sperr) – mindestens ein Teil „optimieren“."""
    for c in contacts or []:
        if c.get("type", KONTAKT_VERBUND) != KONTAKT_VERBUND:
            return ("Topologie: nur verbundene Bauteile – ein Kontakt hat eine andere Art als „Verbund“ (reibungsfrei, "
                    "mit Reibung oder ohne Abheben ist in der Topologieoptimierung noch nicht möglich). Kontaktart auf "
                    "„Verbund“ stellen.")
    if rollen is not None and ROLLE_OPT not in rollen:
        return "Topologie: mindestens ein Bauteil muss die Rolle „optimieren“ (Bauraum) haben."
    for bc in bcs:
        t, st = bc.get("type"), str(bc.get("subtype", ""))
        if t == "gravity":
            return "Topologieoptimierung: Schwerkraft wird nicht unterstützt (Last hängt von der Dichte ab)."
        try:
            art = art_von_bc(bc)
        except ValueError as e:                              # unbekannter Text/Kennung: melden statt still rechnen
            return f"Topologieoptimierung: {e}"
        if art == Art.SCHRAUBE:
            return "Topologieoptimierung: Schraubenvorspannung wird nicht unterstützt."
        try:                                                 # L2b: Lastschritte (Faktoren je Schritt) gibt es hier nicht
            if schrittzahl([bc]) > 1:
                return (f"Topologieoptimierung: Lastschritte werden nicht unterstützt (Randbedingung „{bc.get('display') or st or t}“ "
                        "hat Angaben für mehrere Schritte) – die Optimierung rechnet eine Last in einem Schritt.")
        except SchrittFehler as e:
            return f"Topologieoptimierung: {e}"
        if art in VERSCHIEBUNGSARTEN:
            return "Topologieoptimierung: vorgegebene Verschiebungen werden nicht unterstützt (nur Lager und Lasten)."
        # A2: Kennung statt Teilstring – „Scharnier/Pinned (… kein Gelenk)“ fiel bis v4.2.29 unter „Gelenk“, wirkt aber
        # wie Fest (Fläche darf schrumpfen wie bei Fest)
        if bc.get("schrumpfen") and (rechenart(bc, art) in (Art.STARRE_KOPPLUNG, Art.MOMENT, Art.PUNKTLAST, Art.KANTENLAST)
                                     or art in LAGER_GELENK):     # LG1: Fernpunkt-Last starr = Starre Kopplung
            return (f"Topologieoptimierung: „Fläche darf schrumpfen“ geht nicht bei {st or 'Punkt-/Kantenlast'} "
                    f"(starre Fläche, Moment ohne Resultierende bzw. Punkt/Kante) – dort Haken entfernen.")
    if not any(bc.get("type") == "force" for bc in bcs):
        return "Topologieoptimierung: mindestens eine Last nötig."
    if not any(bc.get("type") == "support" for bc in bcs):
        return "Topologieoptimierung: mindestens ein Lager nötig."
    return None


def topologie_modell(cad_parts, rollen, contacts, mats, voxel_mesh, log=print):
    """Rechenmodell der Topologie für Baugruppen (TO2, ab v5.3.3, Doku 39). Sperrbereich-Teile fallen aus dem Netz (sie
    tragen nicht); Bauraum-Zellen, deren Mittelpunkt in einem festen Teil oder Sperrbereich liegt, werden leer
    (ZELLE_LEER). Für Kontakt und Randzellen wird der Bauraum zugeschnitten (Bauraum − überlappende feste Teile −
    Sperrbereiche, Boolesche Differenz) – sonst läge die Oberfläche des festen Teils im Inneren des Bauraums und der
    Verbund fände dort keine Gegenpunkte. Zwischen Bauraum und festem Teil, die sich berühren und noch keinen Kontakt
    haben, wird ein Verbund angelegt.
    Rückgabe dict: vox (Netz ohne Sperrbereich-Teile, Bauteilnummern neu), behalten (Zellindizes in voxel_mesh), meshes,
    mats, contacts (umnummeriert), rolle (je Zelle), rollen (je neuem Teil), feste [(Netz, Werkstoff)], meldungen."""
    try:
        from src.geometry.voxelizer import cell_parts, PART_ARRAY, _inside_mask
        from src.physics.contact import detect_contact_pairs, DEFAULT_CLOSE_GAP, default_search_distance
    except ImportError:
        from geometry.voxelizer import cell_parts, PART_ARRAY, _inside_mask
        from physics.contact import detect_contact_pairs, DEFAULT_CLOSE_GAP, default_search_distance
    n_t = len(cad_parts)
    rollen = rollen_von({"rollen": rollen}, n_t)
    meld = []
    neu = [i for i in range(n_t) if rollen[i] != ROLLE_SPERR]
    a2n = {a: k for k, a in enumerate(neu)}
    cp = cell_parts(voxel_mesh)
    behalten = np.flatnonzero(np.isin(cp, neu))
    if len(behalten) == len(cp) and all(a2n[i] == i for i in neu):
        vox = voxel_mesh
    else:
        vox = voxel_mesh.extract_cells(behalten)
        vox.cell_data[PART_ARRAY] = np.asarray([a2n[int(p)] for p in cp[behalten]], dtype=np.int32)
    cp_t = cell_parts(vox)
    leer_t = [i for i in neu if not np.any(cp_t == a2n[i])]
    if leer_t:                                           # Überlappung: das Voxelnetz hat dort gar keine Zellen (Doku 33 „TO2“)
        raise ValueError("Topologie: " + ", ".join(f"„{cad_parts[i].get('name', i + 1)}“" for i in leer_t) + " hat keine "
                         "Voxel – meist überlappt es ein anderes Bauteil (überlappende Bauteile kann das Netz nicht "
                         "abbilden). Abhilfe: den Bauraum so modellieren, dass er das feste Teil nur berührt (in der "
                         "Geometriebearbeitung das feste Teil vom Bauraum abziehen), oder feiner vernetzen.")
    centers = np.asarray(vox.cell_centers().points, dtype=np.float64)
    rolle = np.where(np.isin(cp_t, [a2n[i] for i in neu if rollen[i] == ROLLE_FEST]), ZELLE_FEST, ZELLE_OPT)
    werkzeuge = [i for i in range(n_t) if rollen[i] in (ROLLE_FEST, ROLLE_SPERR)]
    meshes = {i: cad_parts[i]["mesh"] for i in neu}      # Randzellen: Original (passt zum Voxelnetz)
    kmeshes = dict(meshes)                               # Kontakt: zugeschnittener Bauraum
    for i in neu:
        if rollen[i] != ROLLE_OPT:
            continue
        sel = np.flatnonzero(cp_t == a2n[i])
        ueber = []
        for w in werkzeuge:
            pm = cad_parts[w]["mesh"]
            b = np.array(pm.bounds, dtype=np.float64).reshape(3, 2)
            box = sel[np.all((centers[sel] >= b[:, 0]) & (centers[sel] <= b[:, 1]), axis=1)]
            if len(box):
                drin = box[np.asarray(_inside_mask(pm, centers[box]), bool)]
                if len(drin):
                    rolle[drin] = ZELLE_LEER
                    ueber.append(w)
        if not ueber:
            continue
        name = cad_parts[i].get("name", f"Bauteil {i + 1}")
        sh = cad_parts[i].get("shape")
        if sh is None or any(cad_parts[w].get("shape") is None for w in ueber):
            meld.append(f"„{name}“ überlappt {', '.join(cad_parts[w].get('name', str(w + 1)) for w in ueber)} – ohne "
                        "CAD-Körper kein Zuschnitt: die überlappenden Voxel bleiben leer, verbunden ist nur, wo sich die "
                        "Oberflächen berühren.")
            continue
        try:                                             # Bauraum − Werkzeuge (Boolesche Differenz, OpenCASCADE)
            try:
                from src.geometry.geometry_edit import _boolean
                from src.geometry.importer import part_from_solid
            except ImportError:
                from geometry.geometry_edit import _boolean
                from geometry.importer import part_from_solid
            from build123d import Shape
            s_ = sh.wrapped if hasattr(sh, "wrapped") else sh
            for w in ueber:
                t_ = cad_parts[w]["shape"]
                s_ = _boolean("cut", s_, t_.wrapped if hasattr(t_, "wrapped") else t_).Shape()
            kmeshes[i] = part_from_solid(name, Shape(s_))["mesh"]
            log(f"Topologie: Bauraum „{name}“ um {len(ueber)} überlappende(s) Teil(e) zugeschnitten")
        except Exception as e:                           # noqa: BLE001 – Rückfall: Zellmaske, Meldung
            meld.append(f"Zuschnitt von „{name}“ fehlgeschlagen ({e}) – überlappende Voxel bleiben leer, verbunden ist "
                        "nur, wo sich die Oberflächen berühren.")
    m_list = [kmeshes[i] for i in neu]
    kont = []
    for c in contacts or []:
        a, b = int(c["part_a"]), int(c["part_b"])
        if a in a2n and b in a2n:
            c2 = dict(c)
            c2["part_a"], c2["part_b"] = a2n[a], a2n[b]
            kont.append(c2)
    have = {tuple(sorted((c["part_a"], c["part_b"]))) for c in kont}
    paare = [(a2n[i], a2n[j]) for i in neu for j in neu if rollen[i] == ROLLE_OPT and rollen[j] == ROLLE_FEST]
    paare = [p for p in paare if tuple(sorted(p)) not in have]
    if paare:
        such = default_search_distance(m_list)
        for a, b in paare:
            if detect_contact_pairs([m_list[a], m_list[b]], search=such):
                kont.append({"part_a": a, "part_b": b, "type": KONTAKT_VERBUND, "mu": 0.2, "search": round(such, 4),
                             "close_gap": DEFAULT_CLOSE_GAP})
                log(f"Topologie: Verbund Bauraum {a + 1} – festes Teil {b + 1} angelegt")
            else:
                meld.append(f"Bauraum (Teil {neu[a] + 1}) und festes Teil {neu[b] + 1} berühren sich nicht – keine "
                            "Verbindung zwischen ihnen.")
    mats_t = [mats[i] if mats and i < len(mats) else None for i in neu]
    return {"vox": vox, "behalten": behalten, "meshes": [meshes[i] for i in neu], "kontakt_meshes": m_list, "mats": mats_t, "contacts": kont, "rolle": rolle,
            "rollen": [rollen[i] for i in neu], "a2n": dict(a2n),
            "form_abbild": {i: (0 if rollen[i] == ROLLE_OPT else 1 + [j for j in neu if rollen[j] == ROLLE_FEST].index(i))
                            for i in neu},
            "feste": [(meshes[i], mats_t[a2n[i]]) for i in neu if rollen[i] == ROLLE_FEST], "meldungen": meld}


def bcs_umnummern(bcs, abbild):
    """Randbedingungen mit neuen Bauteilnummern (part_idx, face_entries[].part_idx) – Topologie-Netz ohne Sperrbereiche
    bzw. Kontrollrechnung (Form = 0, feste Teile 1…). abbild: dict alt → neu; fehlt ein Teil → ValueError."""
    out = []
    for bc in bcs:
        b2 = dict(bc)
        if b2.get("part_idx") is not None:
            if int(b2["part_idx"]) not in abbild:
                raise ValueError(f"Topologie: Randbedingung „{bc.get('display') or bc.get('subtype')}“ liegt auf einem "
                                 "Sperrbereich – Sperrbereiche tragen nicht, Lager/Lasten auf ein anderes Teil legen.")
            b2["part_idx"] = abbild[int(b2["part_idx"])]
        if b2.get("face_entries"):
            fe2 = []
            for fe in b2["face_entries"]:
                if isinstance(fe, dict) and fe.get("part_idx") is not None:
                    if int(fe["part_idx"]) not in abbild:
                        raise ValueError(f"Topologie: Randbedingung „{bc.get('display') or bc.get('subtype')}“ liegt "
                                         "auf einem Sperrbereich – Lager/Lasten auf ein anderes Teil legen.")
                    fe = dict(fe, part_idx=abbild[int(fe["part_idx"])])
                fe2.append(fe)
            b2["face_entries"] = fe2
        out.append(b2)
    return out


def _kontakt_skalieren(setup_cache, rho, cells, p):
    """Baugruppe (TO2): Federsteifigkeit der Verbund-Zeilen wie das Material daneben skalieren (SIMP-Faktor der
    angrenzenden Zellen). Ohne das ist die Feder an leeren Bauraum-Zellen bis 10⁹-mal steifer als das Material – der
    PCG brauchte 354 statt ~18 Iterationen schon bei 40 % Dichte und konvergierte später nicht mehr (Doku 33 „TO2“).
    Die Kontaktfeder behält so das übliche Verhältnis zur Elementsteifigkeit (PENALTY_ALPHA_EQ). Die Ableitung der
    Federenergie nach ρ wird vernachlässigt (Verbund: Relativweg ≈ F/k, Energie klein)."""
    ent = (setup_cache or {}).get("contact")
    cm = ent[1] if isinstance(ent, tuple) and len(ent) > 1 else None
    if cm is None or not len(getattr(cm, "k", ())) or getattr(cm, "nodes", None) is None:
        return
    if getattr(cm, "_k_topo0", None) is None or len(cm._k_topo0) != len(cm.k):
        cm._k_topo0 = np.asarray(cm.k, dtype=np.float64).copy()
    s = TOPO_EMIN + (1.0 - TOPO_EMIN) * np.asarray(rho, dtype=np.float64) ** p
    el = getattr(cm, "elems", None)                      # je Zeile (Zelle Kontaktseite, Zelle Gegenseite)
    if el is not None and len(el) == len(cm.k):
        f = np.minimum(s[np.asarray(el)[:, 0]], s[np.asarray(el)[:, 1]])
    else:
        nd = np.zeros(int(cells.max()) + 1)
        np.maximum.at(nd, cells.ravel(), np.repeat(s, cells.shape[1]))
        f = np.minimum(nd[cm.nodes[:, :8]].mean(axis=1), nd[cm.nodes[:, 8:]].mean(axis=1))
    cm.k = cm._k_topo0 * f


def hexa8_cells(voxel_mesh):
    """Elementknoten in der Reihenfolge des Solvers (VTK_VOXEL → HEXA8, wie WarpSolver.solve)."""
    c = voxel_mesh.cells.reshape(-1, 9)[:, 1:]
    out = c.copy()
    out[:, 2], out[:, 3], out[:, 6], out[:, 7] = c[:, 3], c[:, 2], c[:, 7], c[:, 6]
    return out


def wand_max_hinweis(max_mm, h):
    """Hinweis, wenn die größte Wandstärke kleiner als 3 Voxel ist (das Netz kann sie nicht auflösen; T02 mit 4-mm-Voxeln
    und 6 mm: 41 % Grau, Kontrollrechnung singulär – Doku 33), sonst None."""
    if not max_mm:
        return None
    hv = float(np.max(h))
    if float(max_mm) < MIN_STRUT_VOXELS * hv:
        return (f"Größte Wandstärke {float(max_mm):g} mm ist kleiner als 3 Voxel ({MIN_STRUT_VOXELS * hv:.3g} mm): das Netz "
                f"kann sie nicht auflösen, das Ergebnis ist unzuverlässig (Kontrollrechnung prüfen) – feineres Netz wählen.")
    return None


def strut_filter_radius(width_mm, h):
    """Filterradius (in Voxeln) aus der gewünschten kleinsten Strebenbreite / Mindestwandstärke b (mm): r = b/2, mindestens
    FILTER_RADIUS Voxel (kleinerer Radius trägt das Netz nicht, Schachbrettmuster). Rückgabe (Radius in Voxeln, Hinweis
    oder None). Der Filter ist eine ungefähre Mindestbreite für Material, keine Garantie (Doku 39)."""
    if width_mm is None or float(width_mm) <= 0:
        return FILTER_RADIUS, None
    hv = float(np.max(h))
    b = float(width_mm)
    r = max(0.5 * b / hv, FILTER_RADIUS)
    hint = None
    if b < MIN_STRUT_VOXELS * hv:
        hint = (f"Strebenbreite {b:g} mm ist kleiner als 3 Voxel ({MIN_STRUT_VOXELS * hv:.3g} mm): das Netz kann sie nicht "
                f"auflösen, der Filter wirkt mit dem Mindestradius {FILTER_RADIUS:g} Voxel ({FILTER_RADIUS * hv:.3g} mm) – "
                f"feineres Netz wählen oder die Breite erhöhen.")
    return r, hint


def density_filter(centers, h, radius=FILTER_RADIUS, part=None):
    """Dünnbesetzte Filtermatrix H (Zeilen normiert): ρ = H x. Lineare Gewichte max(0, r − d), r = radius · h;
    Bauteile werden nicht vermischt."""
    from scipy.spatial import cKDTree
    import scipy.sparse as sp
    r = float(radius) * float(np.max(h))
    tree = cKDTree(centers)
    D = tree.sparse_distance_matrix(tree, r, output_type="coo_matrix")
    w = r - D.data
    keep = w > 0
    rows, cols, w = D.row[keep], D.col[keep], w[keep]
    if part is not None:
        same = part[rows] == part[cols]
        rows, cols, w = rows[same], cols[same], w[same]
    n = len(centers)
    H = sp.coo_matrix((w, (rows, cols)), shape=(n, n)).tocsr()
    H = H + sp.identity(n, format="csr") * r          # Eigengewicht: d = 0 steht schon in der Abstandsmatrix (w = r) –
    # die Zelle selbst zählt damit 2r (Befund v4.2.15, Doku 33; so seit v3.13 validiert, bleibt so)
    s = np.asarray(H.sum(axis=1)).ravel()
    return sp.diags(1.0 / s) @ H


def fixed_cells(voxel_mesh, bcs, h, distance=FIX_DISTANCE):
    """Voxel nahe an Flächen mit Lagern oder Lasten (bleiben Material) – außer bei Randbedingungen mit „Fläche darf
    schrumpfen“ (bc["schrumpfen"], ab v4.2.16): dort entscheidet die Optimierung."""
    centers = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    fix = np.zeros(len(centers), dtype=bool)
    lim = float(distance) * float(np.max(h)) + 0.5 * float(np.linalg.norm(h))
    for bc in bcs:
        fm = bc.get("face_mesh")
        if fm is None or bc.get("type") not in ("support", "force") or bc.get("schrumpfen"):
            continue
        fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
        d = points_distance_to_mesh(fm.triangulate(), centers)
        fix |= np.asarray(d) <= lim
    return fix


def _strain_energy(u, cells, Kstd_full, elem_base, custom_idx, Ke_custom, chunk=20000):
    """u_eᵀ K0_e u_e je Voxel mit voller Steifigkeit (Standard: je Werkstoff, Randzellen: eigene Matrix)."""
    n = len(cells)
    out = np.empty(n, dtype=np.float64)
    U = np.asarray(u, dtype=np.float64).reshape(-1, 3)
    for a in range(0, n, chunk):
        b = min(n, a + chunk)
        ue = U[cells[a:b]].reshape(b - a, 24)
        ci = custom_idx[a:b]
        res = np.empty(b - a)
        std = ci < 0
        for m in np.unique(elem_base[a:b][std]):
            sel = np.where(std)[0][elem_base[a:b][std] == m]
            res[sel] = np.einsum("ni,ij,nj->n", ue[sel], Kstd_full[m], ue[sel])
        cut = np.where(~std)[0]
        if len(cut):
            res[cut] = np.einsum("ni,nij,nj->n", ue[cut], Ke_custom[ci[cut]], ue[cut])
        out[a:b] = res
    return out


def _schrumpf_anteile(solver, u, rho, cells, n, p):
    """Fläche darf schrumpfen (ab v4.2.16, Doku 39): Anteil der Lagerfedern an der Nachgiebigkeit und Ableitungen nach ρ
    der dichteabhängigen Lager und Lasten (Daten aus WarpSolver._topo_schrumpfen). c = fᵀu, K u = f(ρ):
    dc/dρ = 2 (∂f/∂ρ)ᵀu − uᵀ (∂K/∂ρ) u. Last f_i = s w_i F0_i (s hält die Resultierende):
    ∂c/∂w_k = 2 s [F0_k·u_k − (R0·F0_k)/D · Σ_i w_i F0_i·u_i], w_k = Mittel von ρ^p der Nachbarzellen von Knoten k.
    Feder k = k0 (E_MIN + (1 − E_MIN) ρ^p): Energie k (cᵀu)², Ableitung −p ρ^(p−1) (1 − E_MIN) k0 (cᵀu)²."""
    c_add, dc = 0.0, np.zeros(n)
    U = u.reshape(-1, 3)
    for fe in getattr(solver, "topo_federn", ()):
        v = np.einsum("rjd,rjd->r", fe["w"], U[fe["nodes"]])
        e0 = fe["k0"] * v * v
        rc = rho[fe["cell"]]
        c_add += float(np.sum((TOPO_EMIN + (1.0 - TOPO_EMIN) * rc ** p) * e0))
        np.add.at(dc, fe["cell"], -p * rc ** (p - 1) * (1.0 - TOPO_EMIN) * e0)
    lasten = getattr(solver, "topo_lasten", ())
    if lasten:
        g = np.zeros(len(U))
        for ld in lasten:
            fu = np.einsum("id,id->i", ld["F0"], U[ld["idx"]])
            a = ld["F0"] @ ld["R0"]
            g[ld["idx"]] += 2.0 * ld["s"] * (fu - a / ld["D"] * float(np.sum(ld["w"] * fu)))
        cnt, q_ = solver._topo_wknoten[1], solver._topo_wknoten[2]
        dc += (g / np.maximum(cnt, 1))[cells].sum(axis=1) * q_ * np.maximum(rho, 1e-12) ** (q_ - 1)
    return c_add, dc


def dehnung(xh, Hm, P):
    """Glatte Dehnung (Dilatation) der Keime xh mit der Kugel Hm: m = (Hm xh^P)^(1/P) (p-Mittel). Ein voller Keim in der
    Kugel gibt (1/N)^(1/P) ≥ DIL_EINZEL, keiner 0 – die Schwelle 0,5 danach liefert genau die gedehnte Keimmenge."""
    return np.maximum(Hm @ (xh ** P), 1e-300) ** (1.0 / P)


def dehnung_transponiert(g, xh, m, Hm, P):
    """Jᵀ g der Dehnung: ∂m_i/∂xh_j = Hm_ij xh_j^(P−1) / m_i^(P−1)."""
    m_ = np.maximum(m, 1e-12)
    return (xh ** (P - 1)) * (Hm.T @ (g / m_ ** (P - 1)))


def _kugel(radius, h):
    """Gitterversätze einer digitalen Kugel |g·h/h_max| ≤ radius (Voxel)."""
    hn = np.asarray(h, dtype=np.float64) / float(np.max(h))
    k = int(np.ceil(radius / hn.min())) + 1
    g = np.stack(np.meshgrid(*[np.arange(-k, k + 1)] * 3, indexing="ij"), axis=-1).reshape(-1, 3)
    return g[np.sum((g * hn) ** 2, axis=1) <= radius * radius + 1e-9]


def wand_radien(min_mm, max_mm, h):
    """Radien (Voxel) der Wandstärken-Bedingungen: Mindestbreite b → Filterradius R = b/2 + ½ Voxel (Kugel |g| < R hat
    entlang der Achse 2⌈R⌉ − 1 ≥ b Voxel); Maximalbreite → verbotene Kugel mit Achsdurchmesser = kleinste unzulässige
    ganze Voxelzahl (gerade Zahl: Kugel ein Voxel größer, dann ist ein Voxel Überbreite möglich). Rückgabe (R_min, r_max)."""
    hv = float(np.max(h))
    r_min = None if not min_mm else max(0.5 * float(min_mm) / hv + 0.5, FILTER_RADIUS)
    r_max = None
    if max_mm:
        n_f = int(np.floor(float(max_mm) / hv + 1e-9)) + 1          # kleinste unzulässige Dicke in Voxeln
        r_max = (n_f - 1) / 2.0 if n_f % 2 == 1 else n_f / 2.0
    return r_min, r_max


def _gitter_maske(voxel_mesh, pad):
    ijk, n = gitter_index(voxel_mesh)
    E = np.zeros(tuple(n + 2 * pad), dtype=bool)
    q = tuple((ijk + pad).T)
    E[q] = True
    return E, q


def _randnah(voxel_mesh, h, radius, innen=None):
    """Zellen, deren Abstand (Mittelpunkte, Voxel) zur nächsten Zelle außerhalb des Bauraums kleiner als radius ist.
    innen: Zellen, die als Material/Bauraum zählen (None = alle; TO2: leere Zellen und bei getrennten Körpern feste Teile
    zählen als außen)."""
    from scipy import ndimage
    E, q = _gitter_maske(voxel_mesh, 1)
    if innen is not None:
        E[q] = False
        E[tuple(a[np.asarray(innen, bool)] for a in q)] = True
    d = ndimage.distance_transform_edt(E, sampling=np.asarray(h, dtype=np.float64) / float(np.max(h)))
    return d[q] < radius - 1e-9


def schrumpf_zone(voxel_mesh, cases, h, radius):
    """Zellen im Abstand ≤ radius (Voxel) von Flächen mit „Fläche darf schrumpfen“ – dort gilt die Mindestwandstärke nicht
    (ab v4.2.21; Nachweis am Ergebnis)."""
    centers = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    zone = np.zeros(len(centers), dtype=bool)
    lim = float(radius) * float(np.max(h))
    for c_ in cases:
        for bc in c_:
            fm = bc.get("face_mesh")
            if fm is None or bc.get("type") not in ("support", "force") or not bc.get("schrumpfen"):
                continue
            fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
            zone |= np.asarray(points_distance_to_mesh(fm.triangulate(), centers)) <= lim
    return zone


def _nahe(voxel_mesh, h, maske, radius):
    """Zellen mit Abstand ≤ radius (Voxel) zu einer Zelle der Maske."""
    from scipy import ndimage
    ijk, n = gitter_index(voxel_mesh)
    M = np.ones(tuple(n), dtype=bool)
    M[tuple(ijk[np.asarray(maske, bool)].T)] = False
    d = ndimage.distance_transform_edt(M, sampling=np.asarray(h, dtype=np.float64) / float(np.max(h)))
    return d[tuple(ijk.T)] <= radius + 1e-9


class GitterFaltung:
    """Filter als Faltung auf dem Voxelgitter statt dünnbesetzter Matrix (ab v4.2.15): y_i = Σ_j K(g_j − g_i) x_j / s_i mit
    symmetrischem Kern K. Speicher nur einige Gitter-Arrays (bei 1 Mio. Voxel ~16 MB je Array) statt 30–120 Einträgen je
    Zelle (dünnbesetzt: bei 1 Mio. Voxel und Kugel-Kernen mehrere GB – Absturz „Unable to allocate“, Doku 33).
    teile: Liste von Zellindizes je Bauteil (Filter mischt Bauteile nicht) oder None. s: Teiler je Zelle (None = 1).
    Unterstützt A @ x und A.T @ g wie eine Matrix."""

    def __init__(self, voxel_mesh, kern, s=None, teile=None, fft=False):
        ijk, n = gitter_index(voxel_mesh)
        k = np.array(kern.shape) // 2
        self.ijk = tuple((ijk + k).T)                    # Rand um den Kern breit: Werte außerhalb sind 0
        self.shape = tuple(n + 2 * k)
        self.kern = np.asarray(kern, dtype=np.float64)
        self.m = len(ijk)
        self.teile = teile
        self.s = None
        if s is None and teile is not None and len(teile) > 1:
            s = np.ones(self.m)
        self.s = None if s is None else np.asarray(s, dtype=np.float64)
        # fft (ab v5.3.60, TO5): Faltung über die schnelle Fourier-Transformation statt direkt – nur für den Dichtefilter
        # (Kern symmetrisch, Werte 0…1). Direkt kostete die Kragscheibe (160 000 Voxel, Kern 11³) 0,43 s je Aufruf, die
        # Volumensuche ruft den Filter ~54-mal je Iteration auf (23,5 von 27 s je Iteration, Doku 33 „TO5“). Nicht für die
        # Kugeln der Wandstärken: deren Dehnung (Hm xh^P)^(1/P) braucht exakte Nullen, die FFT liefert dort Rundungsreste.
        self.fft = bool(fft) and np.allclose(self.kern, self.kern[::-1, ::-1, ::-1])
        self._kern_fft = None
        self.T = _GitterFaltungT(self)

    def _korreliere(self, X):
        from scipy import ndimage
        if not self.fft:
            return ndimage.correlate(X, self.kern, mode="constant", cval=0.0)
        from scipy import fft as sfft
        k = np.array(self.kern.shape) // 2
        form = [sfft.next_fast_len(int(a + b - 1), real=True) for a, b in zip(X.shape, self.kern.shape)]
        if self._kern_fft is None or self._kern_fft[0] != tuple(form):
            self._kern_fft = (tuple(form), sfft.rfftn(self.kern, form))
        Y = sfft.irfftn(sfft.rfftn(X, form) * self._kern_fft[1], form)
        Y = Y[tuple(slice(int(a), int(a) + int(b)) for a, b in zip(k, X.shape))]
        # Rundungsreste der FFT (~1e-16 · Σ|K|·max|X|) auf 0 setzen: dort ist die direkte Faltung exakt 0
        Y[np.abs(Y) <= 1e-12 * float(np.sum(np.abs(self.kern))) * max(float(np.max(np.abs(X))), 1e-300)] = 0.0
        return Y

    def _falte(self, v):
        out = np.zeros(self.m)
        for sel in (self.teile if self.teile is not None and len(self.teile) > 1 else [None]):
            X = np.zeros(self.shape)
            if sel is None:
                X[self.ijk] = v
                out = self._korreliere(X)[self.ijk]
            else:
                q = tuple(a[sel] for a in self.ijk)
                X[q] = v[sel]
                out[sel] = self._korreliere(X)[q]
        return out

    def __matmul__(self, x):
        y = self._falte(np.asarray(x, dtype=np.float64))
        return y if self.s is None else y / self.s


class _GitterFaltungT:
    def __init__(self, A):
        self.A = A

    def __matmul__(self, g):
        g = np.asarray(g, dtype=np.float64)
        return self.A._falte(g if self.A.s is None else g / self.A.s)


def _kern_kugel(radius, h):
    off = _kugel(radius, h)
    k = int(np.abs(off).max())
    K = np.zeros((2 * k + 1,) * 3)
    K[tuple((off + k).T)] = 1.0
    return K, len(off)


def _kugel_matrix(voxel_mesh, h, radius, teile=None):
    """Mittel über die digitale Kugel |g| ≤ radius je Zelle als Gitterfaltung; Zellen außerhalb des Bauraums zählen leer
    (Teiler = ganze Kugel). teile: Zellgruppen, die sich nicht mischen (Baugruppe: leere Zellen getrennt, sonst
    überschreiben sie am selben Gitterplatz das feste Teil). Rückgabe (Operator, Zellen je Kugel)."""
    K, nk = _kern_kugel(radius, h)
    A = GitterFaltung(voxel_mesh, K / nk, teile=teile)
    if teile is not None and len(teile) > 1:
        A.s = None                                       # Teiler = ganze Kugel wie ohne Gruppen
    return A, nk


def density_filter_gitter(voxel_mesh, h, radius=FILTER_RADIUS, part=None):
    """Dichtefilter wie density_filter (lineare Gewichte max(0, r − d), r = radius · h_max, die Zelle selbst mit 2r,
    Zeilen normiert, Bauteile getrennt), als Gitterfaltung (ab v4.2.15, gleiche Werte bis auf Rundung)."""
    hn = np.asarray(h, dtype=np.float64)
    r = float(radius) * float(np.max(hn))
    k = np.ceil(r / hn - 1e-9).astype(int)
    g = np.stack(np.meshgrid(*[np.arange(-k[i], k[i] + 1) for i in range(3)], indexing="ij"), axis=-1)
    d = np.sqrt(np.sum((g * hn) ** 2, axis=-1))
    K = np.maximum(r - d, 0.0)
    K[tuple(k)] += r                                     # Mitte doppelt wie in density_filter (seit v3.13 so validiert)
    teile = None
    if part is not None:
        part = np.asarray(part)
        teile = [np.flatnonzero(part == p_) for p_ in np.unique(part)]
    A = GitterFaltung(voxel_mesh, K, teile=teile, fft=True)
    A.s = A._falte(np.ones(A.m))
    return A


def _mma_schritt(st, x, df0, f, df, move=MOVE):
    """Ein Schritt MMA (Methode der bewegten Asymptoten, Svanberg 1987) für min f0 mit f_i ≤ 0, 0 ≤ x ≤ 1. Teilproblem mit
    Hilfsgrößen y_i (Strafe MMA_C, quadratisch 1), gelöst über das duale Problem (λ ≥ 0, L-BFGS-B). st: Zustand
    (x1, x2, L, U) über die Iterationen. df0: ∂f0/∂x, f: (m,), df: (m, n). Rückgabe: neues x."""
    from scipy.optimize import minimize
    k = st.setdefault("k", 0) + 1
    st["k"] = k
    x1, x2 = st.get("x1"), st.get("x2")
    if k <= 2 or x1 is None or x2 is None:
        L, U = x - 0.5, x + 0.5
    else:
        sg = (x - x1) * (x1 - x2)
        gam = np.where(sg < 0, 0.7, np.where(sg > 0, 1.2, 1.0))
        L = x - gam * (x1 - st["L"])
        U = x + gam * (st["U"] - x1)
        L = np.clip(L, x - 10.0, x - 0.01)
        U = np.clip(U, x + 0.01, x + 10.0)
    a_ = np.maximum.reduce([np.zeros_like(x), L + 0.1 * (x - L), x - move])
    b_ = np.minimum.reduce([np.ones_like(x), U - 0.1 * (U - x), x + move])
    ux, xl = U - x, x - L

    def pq(d):
        pp = ux ** 2 * (1.001 * np.maximum(d, 0) + 0.001 * np.maximum(-d, 0) + 1e-5)
        qq = xl ** 2 * (0.001 * np.maximum(d, 0) + 1.001 * np.maximum(-d, 0) + 1e-5)
        return pp, qq
    p0, q0 = pq(df0)
    P, Q = zip(*[pq(df[i]) for i in range(len(f))])
    P, Q = np.array(P), np.array(Q)
    r = np.asarray(f, dtype=np.float64) - np.sum(P / ux + Q / xl, axis=1)

    def x_von(lam):
        Pl, Ql = p0 + lam @ P, q0 + lam @ Q
        sp_, sq_ = np.sqrt(Pl), np.sqrt(Ql)
        return np.clip((sp_ * L + sq_ * U) / (sp_ + sq_), a_, b_), Pl, Ql

    def minus_w(lam):
        xx, Pl, Ql = x_von(lam)
        y = np.maximum(0.0, lam - MMA_C)
        w = float(np.sum(Pl / (U - xx) + Ql / (xx - L)) + lam @ r + np.sum(MMA_C * y + 0.5 * y ** 2 - lam * y))
        gi = P @ (1.0 / (U - xx)) + Q @ (1.0 / (xx - L)) + r - y
        return -w, -gi
    lam0 = st.get("lam", np.ones(len(f)))
    res = minimize(minus_w, lam0, jac=True, method="L-BFGS-B", bounds=[(0.0, None)] * len(f),
                   options={"maxiter": 200, "gtol": 1e-10})
    st["lam"] = res.x
    xn = x_von(res.x)[0]
    st["x2"], st["x1"], st["L"], st["U"] = x1, x.copy(), L, U
    return xn


def _abschluss_mindest(x, fix, design, Hm, fert, vol_frac, vf, ijk=None, n=None):
    """Form mit garantierter Mindestbreite aus dem Entwurf: Keime = {x ≥ t} ∪ feste Zellen, Form = alle Zellen mit einem
    Keim in der Kugel |g| < R (genaue Dehnung), danach Fertigungsbedingungen als „irgendeine Zelle“ (Spiegelbild, ganze
    Extrusionslinie, alles unterhalb – jede bleibt eine Vereinigung ganzer Kugeln). t per Bisektion auf das Zielvolumen.
    Liegen danach nicht alle festen Zellen (Lager-/Lastzonen) in einem zusammenhängenden Stück (Keime knapp unter t fielen
    weg, der Lastpfad riss – Doku 33), wird t in Schritten von 0,02 gesenkt, bis die Form verbunden ist (Volumen dann etwas
    über dem Ziel). Rückgabe (Dichte 0/1, dict t, volumen, verbunden)."""
    def form(t):
        k = (x >= t) & design
        S = (Hm @ k.astype(np.float64)) > 0
        if fert is not None:
            S = fert.anwenden(S.astype(np.float64)) > 1e-12
            fert._src = None
        S = S | fix
        return S.astype(np.float64)

    def vol(S):
        return float(np.sum(S * vol_frac) / np.sum(vol_frac))
    lo, hi = 0.0, 1.0 + 1e-9                             # Volumen fällt mit t
    for _ in range(40):
        t = 0.5 * (lo + hi)
        if vol(form(t)) > vf:
            lo = t
        else:
            hi = t
    S_hi, S_lo = form(hi), form(lo)                      # nächstes Volumen am Ziel wählen
    S, t = (S_hi, hi) if abs(vol(S_hi) - vf) <= abs(vol(S_lo) - vf) else (S_lo, lo)

    def verbunden(S_):
        if ijk is None or not fix.any():
            return True
        from scipy import ndimage
        B = np.zeros(tuple(n), dtype=bool)
        # Baugruppe: zwei Zellen am selben Gitterplatz (festes Teil und Bauraum an der Grenzfläche) → Material, wenn eine
        # voll ist (wie wandstaerke_pruefen). Mit B[…] = S_ überschrieb die leere Bauraum-Zelle das feste Teil, der Block
        # galt als abgetrennt, t fiel bis 0,05 und die Form wurde 42–63 % zu dick (TO5, test_topopt_baugruppe c)
        np.logical_or.at(B, tuple(ijk.T), S_ > 0.5)
        lab, _ = ndimage.label(B)
        return len(np.unique(lab[tuple(ijk[fix].T)])) == 1
    ok = verbunden(S)
    while not ok and t > 0.05:
        t = max(0.05, t - 0.02)
        S = form(t)
        ok = verbunden(S)
    return S, {"t": float(t), "volumen": vol(S), "verbunden": bool(ok)}


def _abschluss_maximal(voxel_mesh, x, t, fix, design, Hm, r_max, leer=None, ohne=None, max_schritte=400):
    """Maximalbreite am fertigen Ergebnis garantieren (TO6, Doku 33 „TO6“). Die Form des genauen Abschlusses ist die
    Vereinigung der Mindestbreiten-Kugeln um die Keime {x ≥ t} (dazu die festen Zellen). Liegt danach noch eine Kugel
    |g| ≤ r_max ganz im Material (dieselbe Kugel und Zählung wie wandstaerke_pruefen), wird in ihr die Zelle gesucht, die
    von den wenigsten Keimen bedeckt ist (Oberfläche), und alle Keime, deren Kugel diese Zelle bedeckt, fallen weg: eine
    Delle von einer Mindestbreiten-Kugel. Die Form bleibt eine Vereinigung ganzer Kugeln – die Mindestbreite bleibt
    garantiert (ein einzelnes geleertes Voxel ließ daneben bis zu 5,5 % zu dünne Stellen zurück, Doku 33).
    Grund: die glatte Ersatzbedingung des Optimierers (G ≤ MAXB_TOL) und der genaue Abschluss unterscheiden sich um
    einzelne Voxel je Kugel; der Nachweis kippte bei Störungen von 1e-9 im Rechenweg zwischen 0 und 43 % „dicker“.
    ohne: Zellen, die der Nachweis nicht als Material sieht (getrennte Wandstärke: festes Teil). Kugeln, in denen keine
    Zelle so zu leeren ist (nur feste Zellen / Lagerzonen), bleiben und zählen in rest.
    Rückgabe (Dichte 0/1, dict keime = entfernte Keime, rest = verbliebene volle Kugeln) oder (None, dict) ohne Änderung."""
    from scipy import ndimage
    try:
        from src.physics.solver import get_voxel_spacing
    except ImportError:
        from physics.solver import get_voxel_spacing
    h = get_voxel_spacing(voxel_mesh)
    ijk, n = gitter_index(voxel_mesh)
    pad = int(np.ceil(r_max)) + 2
    off = _kugel(r_max, h)
    kk = int(np.abs(off).max())
    B = np.zeros((2 * kk + 1,) * 3, dtype=bool)
    B[tuple((off + kk).T)] = True
    lin = np.ravel_multi_index(tuple((ijk + pad).T), tuple(n + 2 * pad))
    order = np.argsort(lin, kind="stable")
    lin_s = lin[order]
    ohne = np.zeros(len(x), bool) if ohne is None else np.asarray(ohne, bool)
    leer_ = np.zeros(len(x), bool) if leer is None else np.asarray(leer, bool)
    keim = (np.asarray(x) >= t) & design

    def bedeckung(k_):
        return Hm @ k_.astype(np.float64)

    def form(cov_):
        S_ = (cov_ > 0) | fix
        S_[leer_] = False
        return S_
    cov = bedeckung(keim)
    rho = form(cov)
    weg, rest, ausgelassen = 0, 0, set()
    for _ in range(int(max_schritte)):
        G_ = np.zeros(tuple(n + 2 * pad), dtype=bool)
        np.logical_or.at(G_, tuple((ijk + pad).T), rho & ~ohne)
        E = np.argwhere(ndimage.binary_erosion(G_, structure=B))
        E = [p_ for p_ in E if tuple(p_) not in ausgelassen]
        if not E:
            break
        p_ = E[0]
        pl = np.ravel_multi_index(tuple((p_ + off).T), tuple(n + 2 * pad))
        a_, b_ = np.searchsorted(lin_s, pl, "left"), np.searchsorted(lin_s, pl, "right")
        zellen = np.concatenate([order[a:b] for a, b in zip(a_, b_)]) if len(pl) else np.zeros(0, int)
        zellen = zellen[rho[zellen] & ~fix[zellen] & ~leer_[zellen] & ~ohne[zellen] & (cov[zellen] > 0)]
        if not len(zellen):
            ausgelassen.add(tuple(p_))                   # nur feste Zellen / Lagerzonen in der Kugel
            continue
        c_ = int(zellen[np.argmin(cov[zellen])])
        e_ = np.zeros(len(x))
        e_[c_] = 1.0
        nb = (Hm @ e_) > 0                               # Keime, deren Kugel die Zelle bedeckt (Kugel symmetrisch)
        weg += int(np.sum(keim & nb))
        keim &= ~nb
        cov = bedeckung(keim)
        rho = form(cov)
    else:
        rest = -1                                        # Schrittgrenze erreicht (nicht gemessen)
    G_ = np.zeros(tuple(n + 2 * pad), dtype=bool)
    np.logical_or.at(G_, tuple((ijk + pad).T), rho & ~ohne)
    if rest == 0:
        rest = int(ndimage.binary_erosion(G_, structure=B).sum())
    return rho.astype(np.float64), {"keime": weg, "rest": rest}


def wandstaerke_pruefen(voxel_mesh, rho, r_min=None, r_max=None, ausnahme=None, level=0.5):
    """Nachweis am Ergebnis (Material ρ ≥ level, außerhalb des Bauraums leer): Anteil des Materials, das eine Öffnung mit
    der Kugel |g| < r_min entfernt (dünner als die Mindestbreite), und Anteil, der in einer ganz gefüllten Kugel |g| ≤ r_max
    liegt (dicker als die Maximalbreite). ausnahme: Zellen, die nicht zählen (Lager-/Lastzonen und Nachbarn)."""
    from scipy import ndimage
    try:
        from src.physics.solver import get_voxel_spacing
    except ImportError:
        from physics.solver import get_voxel_spacing
    h = get_voxel_spacing(voxel_mesh)
    ijk, n = gitter_index(voxel_mesh)
    pad = int(np.ceil(max(r_min or 0, r_max or 0))) + 2
    S = np.zeros(tuple(n + 2 * pad), dtype=bool)
    q = tuple((ijk + pad).T)
    np.logical_or.at(S, q, np.asarray(rho) >= level)    # Baugruppe: zwei Zellen am selben Platz → Material, wenn eine voll
    zaehl = S[q] & (np.ones(len(ijk), bool) if ausnahme is None else ~np.asarray(ausnahme, bool))
    out = {"duenn": 0.0, "dick": 0.0}

    def struktur(off):
        k = int(np.abs(off).max())
        B = np.zeros((2 * k + 1,) * 3, dtype=bool)
        B[tuple((off + k).T)] = True
        return B
    if r_min:
        off = _kugel(r_min - 1e-6, h)
        off = off[np.sum((off * (np.asarray(h) / np.max(h))) ** 2, axis=1) < r_min ** 2 - 1e-9]
        O = ndimage.binary_opening(S, structure=struktur(off))
        out["duenn"] = float(np.sum(zaehl & ~O[q]) / max(int(zaehl.sum()), 1))
    if r_max:
        B = struktur(_kugel(r_max, h))
        O = ndimage.binary_dilation(ndimage.binary_erosion(S, structure=B), structure=B)
        out["dick"] = float(np.sum(zaehl & O[q]) / max(int(zaehl.sum()), 1))
    return out


def heaviside(r, eta, beta):
    """Glatte Schwelle (Projektion) bei eta mit Steilheit beta; 0 → 0, 1 → 1."""
    a, b = np.tanh(beta * eta), np.tanh(beta * (1.0 - eta))
    return (a + np.tanh(beta * (np.asarray(r) - eta))) / (a + b)


def heaviside_ableitung(r, eta, beta):
    a, b = np.tanh(beta * eta), np.tanh(beta * (1.0 - eta))
    return beta * (1.0 - np.tanh(beta * (np.asarray(r) - eta)) ** 2) / (a + b)


def form_zusammenhang(voxel_mesh, rho, fix, level=0.5):
    """Form (ρ ≥ level) in zusammenhängende Teile zerlegen (Flächennachbarn im Gitter). Teile ohne feste Zelle (Lager/Last)
    tragen nichts und werden entfernt (ρ = 0). Liegen die festen Zellen in mehr als einem Teil, ist die Form zerfallen:
    Lager und Last sind nicht verbunden, eine Kontrollrechnung wäre wertlos. Rückgabe (ρ, dict teile, lose_voxel,
    zerfallen, meldung)."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    rho = np.asarray(rho, dtype=np.float64).copy()
    fix = np.asarray(fix, dtype=bool)
    ijk, n = gitter_index(voxel_mesh)
    idx = np.flatnonzero(rho >= level)
    if idx.size == 0:
        return rho, {"teile": 0, "lose_voxel": 0, "zerfallen": True, "meldung": "Form leer"}
    G = -np.ones(int(np.prod(n)), np.int64)
    G[np.ravel_multi_index(tuple(ijk[idx].T), tuple(n))] = np.arange(idx.size)
    G = G.reshape(tuple(n))
    r, c = [], []
    for a in range(3):
        A = np.moveaxis(G, a, 0)
        u, v = A[:-1].ravel(), A[1:].ravel()
        k = (u >= 0) & (v >= 0)
        r.append(u[k])
        c.append(v[k])
    r, c = np.concatenate(r), np.concatenate(c)
    nc, lab = connected_components(coo_matrix((np.ones(r.size), (r, c)), shape=(idx.size, idx.size)), directed=False)
    mit_fix = np.zeros(nc, dtype=bool)
    mit_fix[lab[fix[idx]]] = True
    lose = ~mit_fix[lab]
    if mit_fix.any():
        rho[idx[lose]] = 0.0
    n_fix = int(mit_fix.sum())
    zerfallen = n_fix != 1
    meldung = None
    if zerfallen:
        meldung = (f"Die Form zerfällt in {n_fix} getrennte Teile – Lager und Lasten sind nicht durch Material verbunden. "
                   f"Die Kontrollrechnung ist damit nicht aussagekräftig. Abhilfe: größeres Zielvolumen, feineres Netz oder "
                   f"kleinere Mindestwandstärke.")
    return rho, {"teile": int(nc), "lose_voxel": int(lose.sum()) if mit_fix.any() else 0, "zerfallen": zerfallen,
                 "meldung": meldung}


def quantize(rho):
    L = TOPO_LEVELS
    return np.clip(np.rint(rho * (L - 1)), 0, L - 1) / (L - 1)


def load_cases_from(bcs, case_of_load=None):
    """Lastfälle: Lager gelten in allen Fällen, jede Last in ihrem Fall. case_of_load: Lastfall-Nummer (1, 2, …) je
    Last in der Reihenfolge von bcs (None = alle Lasten in Fall 1). Rückgabe: Liste von Randbedingungs-Listen."""
    supports = [b for b in bcs if b.get("type") != "force"]
    loads = [b for b in bcs if b.get("type") == "force"]
    nums = list(case_of_load) if case_of_load is not None else [1] * len(loads)
    if len(nums) != len(loads):
        raise ValueError("je Last eine Lastfall-Nummer")
    cases = []
    for k in sorted(set(int(n) for n in nums)):
        sel = [ld for ld, n in zip(loads, nums) if int(n) == k]
        if sel:
            cases.append(supports + sel)
    return cases


def _oc_volume(x, dcx, dvx, design, H, vol_frac, target, fix=None, phys=None, stand=None):
    """OC-Schritt mit Bisektion auf das Zielvolumen (gefilterte Dichte). fix: feste Zellen – zählen mit Dichte 1 ins
    Volumen, wie in optimize (rho[fix] = 1); ohne diese Zeile zählte das Zielvolumen sie zu klein (H @ x < 1 dort).
    phys(x) → physikalische Dichte (mit Fertigungsbedingungen, ab v4.2.15) ersetzt H @ x mit fix. stand: dict mit dem
    Multiplikator der Vor-Iteration – dann Bisektion im Logarithmus ab einer Klammer um diesen Wert (gleiche relative
    Genauigkeit, ~25 statt ~50 Auswertungen von phys; Bracket 328 000 Voxel, Doku 33)."""
    dvx = np.maximum(dvx, 1e-12 * max(float(np.max(dvx[design])), 1e-300))   # Zellen ohne Wirkung (hinter einem Maximum)
    l1, l2 = 0.0, 1e9 * max(float(np.max(-dcx[design])), 1e-30) / max(float(np.min(dvx[design])), 1e-30)
    x_new = x.copy()

    def volumen(lm):
        B = np.sqrt(np.maximum(-dcx[design], 0.0) / (lm * dvx[design]))
        x_new[design] = np.clip(x[design] * B, np.maximum(0.0, x[design] - MOVE), np.minimum(1.0, x[design] + MOVE))
        return float(np.sum(phys(x_new) * vol_frac))
    if phys is not None and stand is not None and stand.get("lam"):
        lo, hi = stand["lam"] / 4.0, stand["lam"] * 4.0
        for _ in range(60):                              # Klammer aufweiten, bis vol(lo) > Ziel ≥ vol(hi)
            if volumen(lo) <= target:
                lo /= 16.0
            elif volumen(hi) > target:
                hi *= 16.0
            else:
                break
        while hi / lo - 1.0 > 2e-6:
            lm = np.sqrt(lo * hi)
            if volumen(lm) > target:
                lo = lm
            else:
                hi = lm
        stand["lam"] = hi
        volumen(hi)
        return x_new
    while (l2 - l1) / max(l1 + l2, 1e-300) > 1e-6:
        lm = 0.5 * (l1 + l2)
        B = np.sqrt(np.maximum(-dcx[design], 0.0) / (lm * dvx[design]))
        x_new[design] = np.clip(x[design] * B, np.maximum(0.0, x[design] - MOVE), np.minimum(1.0, x[design] + MOVE))
        if phys is not None:
            rho_new = phys(x_new)
        else:
            rho_new = H @ x_new
            if fix is not None:
                rho_new[fix] = 1.0
        if float(np.sum(rho_new * vol_frac)) > target:
            l1 = lm
        else:
            l2 = lm
    if stand is not None:
        stand["lam"] = l2
    return x_new


def optimize(make_solver, voxel_mesh, bcs, h, volume_fraction, max_iter=MAX_ITER, tol=TOL, progress=None,
             log=print, cancelled=None, case_of_load=None, x0=None, cut_cache=None, cases=None,
             filter_radius=FILTER_RADIUS, fertigung=None, mindestbreite=None, maximalbreite=None, fortsetzen=None,
             rolle=None, wand_gemeinsam=True, projektion=True):
    """
    projektion (ab v5.3.5): immer Schwarz-Weiß-Projektion (Form hängt zusammen); False nur für Ziel Spannung (dort mit
    Projektion am Zugstab 95 % statt 50–75 % Volumen, Doku 33 TO4) – die zerfallene Form zählt dort als überschritten.
    Baugruppen (TO2, ab v5.3.3): rolle je Zelle (ZELLE_OPT Bauraum, ZELLE_FEST festes Teil: Dichte 1, trägt mit, zählt
    nicht zum Volumen; ZELLE_LEER: Bauraum-Zelle in einem festen Teil oder Sperrbereich, Dichte 0) – None = alles
    Bauraum wie bisher. Zielvolumen = Anteil des Bauraums. wand_gemeinsam: Filter, Mindest- und Maximalwand für Bauraum
    ∪ feste Teile (sonst je Teil; am Übergang bis doppelte Maximalwand).
    Steifigkeit: Summe der Nachgiebigkeiten aller Lastfälle minimal bei Zielvolumen volume_fraction (0…1).
    make_solver(elem_density, cut_cache, bcs_fall) → WarpSolver für dieses Netz und diese Randbedingungen (wie im GUI).
    case_of_load: Lastfall-Nummer je Last (Reihenfolge der Lasten in bcs), None = ein Lastfall. cases: Liste der
    Randbedingungs-Listen je Lastfall (Lastfall-Spalten im Modellbaum, v3.15.1) – ersetzt case_of_load.
    x0: Startentwurf (z. B. aus einem vorigen Lauf), sonst gleichmäßig = Zielvolumen. cut_cache: Randzellen eines
    früheren Laufs auf demselben Netz. filter_radius: Filterradius in Voxeln (strut_filter_radius, ab v4.2.14).
    fertigung: Fertigung (Entformung, Symmetrie, Extrusion); mindestbreite / maximalbreite: Wandstärken in mm mit
    Garantie (ab v4.2.15, Doku 39) – Rückgabe dann zusätzlich fertigung, projektion, wand (Nachweis).
    progress(it, c, vol, change, grau): Rückmeldung je Iteration
    (grau: Grauanteil der Entwurfszellen); cancelled(): falsch = weiter; „abbrechen“ (oder True) bzw. „beenden“ → die
    Schleife endet nach der laufenden Iteration, Rückgabe mit abgebrochen = Modus und zustand (ab v4.2.21; vorher
    Ausnahme TopoptAbbruch). fortsetzen: zustand eines abgebrochenen Laufs mit gleichen Einstellungen und gleichem Netz –
    die Iterationen laufen dort weiter (max_iter zählt insgesamt).
    Rückgabe: dict density, x, fixed, history [(it, c, vol, change, s, grau)], results (je Lastfall), converged, cases,
    volume_fraction, cut_cache, abgebrochen (None | „abbrechen“ | „beenden“), zustand (zum Fortsetzen).
    """
    vf = float(volume_fraction)
    if not 0.02 <= vf <= 0.98:
        raise ValueError("Zielvolumen zwischen 2 % und 98 %")
    cases = [list(c_) for c_ in cases] if cases is not None else load_cases_from(bcs, case_of_load)
    cells = hexa8_cells(voxel_mesh)
    n = len(cells)
    centers = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    r_min, r_max = wand_radien(mindestbreite, maximalbreite, h)
    fix = fixed_cells(voxel_mesh, bcs, h)
    fest_z = leer = bm = ueberdeckt = None               # Baugruppe (TO2): feste/leere Zellen, Bauraum-Maske
    if rolle is not None:
        rolle = np.asarray(rolle, dtype=np.int64)
        if len(rolle) != n:
            raise ValueError("Rolle je Zelle passt nicht zum Netz")
        fest_z, leer, bm = rolle == ZELLE_FEST, rolle == ZELLE_LEER, rolle == ZELLE_OPT
        if not bm.any():
            raise ValueError("Topologie: kein Bauraum (Bauteil mit Rolle „optimieren“) im Netz")
        fix = (fix & ~leer) | fest_z
        if wand_gemeinsam:                               # TO5: Bauraum-Zellen am Gitterplatz einer Zelle des festen Teils
            ijk_u, n_u = gitter_index(voxel_mesh)        # (Grenzfläche, Randzellen beider Teile) – der Platz ist Material
            sch_ = np.ravel_multi_index(tuple(ijk_u.T), tuple(n_u))
            ueberdeckt = bm & np.isin(sch_, sch_[fest_z])
            ueberdeckt = ueberdeckt if ueberdeckt.any() else None
    fert = fertigung if fertigung is not None and fertigung.aktiv else None
    if fert is not None:
        fix = fert.fix_abschluss(fix)                    # gespiegelte / durchextrudierte Lagerzone bleibt Material
        if float(np.mean(fix if bm is None else fix[bm])) >= vf - 0.005:   # z. B. Entformung zur Lastfläche hin
            raise ValueError(f"Fertigungsbedingung ({fert.beschreibung()}): Lager-/Lastzonen und was die Bedingung "
                             f"daraus erzwingt, sind schon {100 * float(np.mean(fix)):.0f} % des Bauraums – nicht weniger "
                             f"als das Zielvolumen {100 * vf:.0f} %. Andere Richtung wählen.")
    design = ~fix if leer is None else ~fix & ~leer
    x = np.full(n, vf) if x0 is None else np.clip(np.asarray(x0, dtype=np.float64).copy(), 0.0, 1.0)
    x[fix] = 1.0
    if leer is not None:
        x[leer] = 0.0
    innen = None if rolle is None else (~leer if wand_gemeinsam else bm)   # Randabstand der Keime (Mindestwand)
    teile_k = ([np.flatnonzero(~leer), np.flatnonzero(leer)] if leer is not None and leer.any() else None)
    Kcut, cidx, vol_frac, elem_base, Kfull = None, None, np.ones(n), None, None
    H = None
    history, results = [], []
    converged = False
    p = TOPO_PENALTY
    # Wandstärken (ab v4.2.15, PT2): Mindestbreite über die Projektion nach Guest mit Filterradius R = b/2 + ½ Voxel,
    # Entwurfszellen näher als R am Rand des Bauraums leer (dann liegt jede Filterkugel ganz im Bauraum); Maximalbreite
    # über lokale Volumenbedingungen (in jeder Kugel mindestens ein Voxel leer), p-Norm, erweitertes Lagrange-Verfahren
    if r_min is not None:
        if r_max is not None and 2 * r_max < 2 * np.ceil(r_min) - 1 + 1:
            raise ValueError(f"Maximalbreite {maximalbreite:g} mm muss größer sein als die Mindestbreite "
                             f"{mindestbreite:g} mm (mindestens ein Voxel)")
        rand = _randnah(voxel_mesh, h, r_min, innen=innen) & ~fix
        design = design & ~rand
        x[rand] = 0.0
        if not design.any():
            raise ValueError(f"Mindestbreite {mindestbreite:g} mm: der Bauraum ist überall dünner – keine Entwurfszelle "
                             f"bleibt mindestens {r_min:.1f} Voxel vom Rand entfernt")
    # Ab v5.3.5 (TO4, Befund des Nutzers): immer mit Projektion. Ohne sie blieb das Ergebnis grau (T02: 71–75 %), die
    # Schwelle 0,5 der Form schnitt die grauen Verbindungen durch – Form in zwei Teile, Lager und Last getrennt (Doku 33)
    proj = "mindest" if r_min is not None else (
        "schwelle" if projektion or (fert is not None and fert.nichtlinear) or r_max is not None else None)
    # Entformung immer mit Projektion (Doku 33: Grauanteil 64 → 0 %)
    beta, beta_it, history_marke = [PROJ_BETA0], {}, []
    if proj is not None and int(max_iter) == MAX_ITER:   # β-Fortsetzung braucht mehr Iterationen
        max_iter = PROJ_MAX_ITER

    def projektion(r_):
        return heaviside(r_, 0.5, beta[0]) if proj is not None else r_

    def projektion_abl(r_):
        return heaviside_ableitung(r_, 0.5, beta[0])
    dil = None
    if r_min is not None:                                # Mindestbreite: Keime (Schwelle auf x) mit der Kugel |g| < R dehnen
        Hm, nm_ = _kugel_matrix(voxel_mesh, h, r_min - 1e-6, teile=teile_k)
        dil = {"Hm": Hm, "P": max(16.0, float(np.ceil(np.log(nm_) / np.log(1.0 / DIL_EINZEL))))}

    def keime(x_):
        xh = heaviside(x_, 0.5, min(beta[0], PROJ_BETA_KEIM))
        xh[fix] = 0.0                                    # feste Zellen sind Material, aber keine Keime (sonst volle
        return xh                                        # Platten an Lager-/Lastflächen, Doku 33)

    def vorprojektion(x_):                               # ρ̃ = H x bzw. gedehnte Keime (fix = 1), dann Fertigung
        if dil is not None:
            rt = dehnung(keime(x_), dil["Hm"], dil["P"])
        else:
            rt = (x_ if H is None else H @ x_).copy()
        rt[fix] = 1.0
        rt = fert.anwenden(rt) if fert is not None else rt
        if leer is not None:                             # Baugruppe: in festen Teilen / Sperrbereichen kein Material
            rt[leer] = 0.0
        return rt

    def phys(x_):                                        # physikalische Dichte des Entwurfs (Volumen, Ergebnis)
        return projektion(vorprojektion(x_))

    def phys_bis(x_):                                    # dasselbe ohne Quellen des Maximums (Bisektion, schneller)
        if dil is not None:
            rt_ = dehnung(keime(x_), dil["Hm"], dil["P"])
        else:
            rt_ = (x_ if H is None else H @ x_).copy()
        rt_[fix] = 1.0
        if fert is not None:
            rt_ = fert.anwenden(rt_, quelle=False)
        if leer is not None:
            rt_[leer] = 0.0
        return projektion(rt_)
    oc_stand = {}
    bester = {"c": np.inf, "x": None, "it": None}   # Wandstärken: bester zulässiger Entwurf
    mb = None
    if r_max is not None:
        Hb, nb_ = _kugel_matrix(voxel_mesh, h, r_max, teile=teile_k)
        mb = {"Hb": Hb, "alpha": 1.0 - 1.0 / nb_, "s": 1.0, "c0": None, "G": None, "gmax": None}
    # Zwischenspeicher über alle Iterationen und Lastfälle (N14, Doku 44 § 8.3): Lagerzeilen, Flächendreiecke,
    # Gitterindizes und Feld-Mapper werden einmal aufgebaut; die Multigrid-Hierarchie nur, wenn Dichtestufen und
    # Lager gleich blieben (sonst Neuaufbau durch die Prüfsumme)
    setup_cache = {}
    it_start, abbruch, nan_meldung = 0, None, None
    results_ok = []                                      # Ergebnisse der letzten Iteration mit endlichen Werten
    if fortsetzen is not None:                           # Zustand eines abgebrochenen Laufs übernehmen (ab v4.2.21)
        z_ = fortsetzen
        if len(z_["x"]) != n:
            raise ValueError("Zwischenstand passt nicht zum Netz (andere Voxelzahl)")
        x, it_start = np.asarray(z_["x"], dtype=np.float64).copy(), int(z_["it"])
        history, history_marke = list(z_["history"]), list(z_["history_marke"])
        beta[0], beta_it = float(z_["beta"]), dict(z_["beta_it"])
        bester.update(z_["bester"])
        oc_stand.update(z_["oc_stand"])
        if mb is not None and z_.get("mb") is not None:
            mb.update(z_["mb"])
        max_iter = max(int(max_iter), it_start + 10)
    for it in range(it_start + 1, int(max_iter) + 1):
        t0 = time.time()
        rt = vorprojektion(x)                            # Filter erst ab der 2. Rechnung (Bauteil je Voxel bekannt)
        rho = quantize(projektion(rt))
        rho[fix] = 1.0
        if leer is not None:
            rho[leer] = 0.0
        results, ce_sum = [], np.zeros(n)
        c_extra, dc_extra = 0.0, np.zeros(n)             # Fläche darf schrumpfen: Lagerfedern und dichteabhängige Last
        for bcs_k in cases:
            solver = make_solver(rho, cut_cache, bcs_k)
            solver.setup_cache = setup_cache
            if rolle is not None:                        # Baugruppe: Verbund-Federn wie das Material daneben
                _kontakt_skalieren(setup_cache, rho, cells, p)
            res = solver.solve()
            results.append(res)
            if cut_cache is None:
                cut_cache = getattr(solver, "cut_result", None)
            if H is None:
                if cut_cache is not None:
                    cidx, Kcut, vol_frac = cut_cache[0], np.asarray(cut_cache[1]), np.asarray(cut_cache[2])
                else:
                    cidx, Kcut = np.full(n, -1, dtype=np.int32), np.zeros((0, 24, 24))
                L = solver.n_levels
                nb = len(solver.Ke_std_np) // L
                Kfull = solver.Ke_std_np.reshape(nb, L, 24, 24)[:, L - 1]
                elem_base = solver.mat_of_part[solver.cell_part]
                part_f = solver.cell_part
                if rolle is not None:                    # Baugruppe: Bauraum-Volumen allein; Filter gemeinsam oder je Teil
                    vol_frac = vol_frac * bm
                    part_f = (np.where(leer, 1, 0) if wand_gemeinsam else
                              np.where(leer, int(np.max(solver.cell_part)) + 1, solver.cell_part))
                H = density_filter_gitter(voxel_mesh, h, radius=filter_radius, part=part_f)
                if dil is not None:                      # Mindestbreite: die Dehnung ersetzt den Dichtefilter
                    import scipy.sparse as sp
                    H = sp.identity(n, format="csr")
            u = np.asarray(res["displacements"], dtype=np.float64)
            ce_sum += _strain_energy(u, cells, Kfull, elem_base, cidx, Kcut)
            c_fl, dc_fl = _schrumpf_anteile(solver, u, rho, cells, n, p)
            c_extra += c_fl
            dc_extra += dc_fl
        s = TOPO_EMIN + (1.0 - TOPO_EMIN) * rho ** p
        c = float(np.sum(s * ce_sum)) + c_extra
        dc = -p * rho ** (p - 1) * (1.0 - TOPO_EMIN) * ce_sum + dc_extra
        if not (np.isfinite(c) and np.all(np.isfinite(dc))):     # Form zerrissen / Rechnung entartet (v4.2.28, O3)
            nan_meldung = (f"Iteration {it}: Nachgiebigkeit bzw. Empfindlichkeit nicht endlich (Entwurf entartet, z. B. "
                           f"Form zerrissen) – Optimierung abgebrochen, letzte gültige Lösung (Iteration {it - 1}) bleibt")
            break
        dv = vol_frac.copy()
        vol = float(np.sum(rho * vol_frac) / np.sum(vol_frac))
        def kette(g_):                                   # ∂/∂ρ → ∂/∂x: Projektion, Fertigung, Dehnung, Filter (Hᵀ)
            g_ = g_.copy()
            if proj is not None:
                g_ = g_ * projektion_abl(rt)
            if fert is not None:
                g_[fix] = 0.0
                g_ = fert.ableitung(g_)
            if dil is not None:
                g_[fix] = 0.0
                xh = keime(x)
                m_ = dehnung(xh, dil["Hm"], dil["P"])
                g_ = heaviside_ableitung(x, 0.5, min(beta[0], PROJ_BETA_KEIM)) * dehnung_transponiert(
                    g_, xh, m_, dil["Hm"], dil["P"])
            return g_
        dc = kette(dc)
        dc[fix] = 0.0
        dv = kette(dv)
        if fert is not None or proj is not None:         # ohne Bedingungen wie bis v4.2.14 (bitgleich)
            dv[fix] = 0.0
        if mb is None:
            x_new = _oc_volume(x, H.T @ dc, H.T @ dv, design, H, vol_frac, vf * float(np.sum(vol_frac)), fix,
                               phys=phys_bis if (fert is not None or proj is not None) else None,
                               stand=oc_stand if (fert is not None or proj is not None) else None)
        else:                                            # Maximalbreite: MMA mit Volumen und lokaler Bedingung
            mb["c0"] = mb["c0"] or max(c, 1e-300)
            rc = projektion(rt)
            rc[fix] = 1.0
            rc_w = rc
            if rolle is not None and not wand_gemeinsam:  # getrennte Körper: feste Teile zählen nicht zur Wand
                rc_w = rc.copy()
                rc_w[fest_z] = 0.0
            if ueberdeckt is not None:                   # gemeinsam: Platz des festen Teils ist voll, auch wenn die
                rc_w = rc.copy()                         # Bauraum-Zelle dort (in der Faltung zuletzt geschrieben) leer ist
                rc_w[ueberdeckt] = 1.0                   # (TO5: sonst sah die Bedingung eine Lücke am Block, Form dicker)
            g_ = (mb["Hb"] @ rc_w) / mb["alpha"]         # > 1: Kugel ganz gefüllt (zu dick)
            if rolle is not None:                        # Kugeln nur um Bauraum-Zellen (Wand des festen Teils frei)
                g_[~bm] = 0.0
            gmax = float(np.max(g_))
            pn = float(np.sum(g_ ** MAXB_P) ** (1.0 / MAXB_P))
            G = mb["s"] * pn - 1.0
            dG = mb["s"] * pn ** (1 - MAXB_P) * (mb["Hb"].T @ (g_ ** (MAXB_P - 1) / mb["alpha"]))
            if ueberdeckt is not None:
                dG[ueberdeckt] = 0.0
            dG = kette(dG)
            dG[fix] = 0.0
            mb["s"] = gmax / max(pn, 1e-300)             # Skalierung p-Norm → echtes Maximum (nächste Iteration)
            mb["G"], mb["gmax"] = G, gmax
            sv = float(np.sum(vol_frac))
            v_c = float(np.sum(rc * vol_frac)) / sv
            dvx_ = (H.T @ dv)[design] / (sv * vf)          # Volumen = Ziel (zwei Bedingungen, ±MMA_VTOL), sonst rutscht
            f_ = np.array([v_c / vf - 1.0, 1.0 - v_c / vf - MMA_VTOL, G])   # es bei steiler Schwelle ab (Doku 33)
            df_ = np.vstack([dvx_, -dvx_, (H.T @ dG)[design]])
            x_new = x.copy()
            x_new[design] = _mma_schritt(mb, x[design], MMA_F0 * (H.T @ dc)[design] / mb["c0"], f_, df_)
        zul = abs(vol - vf) < 0.005 and (mb is None or mb["G"] <= MAXB_TOL)
        if (dil is not None or mb is not None) and beta[0] >= 0.5 * PROJ_BETA_MAX[proj] and zul and c < bester["c"]:
            bester.update(c=c, x=x.copy(), it=it)        # bester zulässiger Entwurf der letzten Stufen (Doku 33)
        change = float(np.max(np.abs(x_new - x)))
        if not (np.isfinite(change) and np.all(np.isfinite(x_new))):   # Dichteänderung nicht endlich (v4.2.28, O3)
            nan_meldung = (f"Iteration {it}: Dichteänderung nicht endlich – Optimierung abgebrochen, letzte gültige Lösung "
                           f"(Iteration {it - 1}) bleibt")
            break
        x = x_new
        results_ok = results
        grau = float(np.mean((rho[design] > GRAU_LO) & (rho[design] < GRAU_HI))) if design.any() else 0.0
        history.append((it, c, vol, change, time.time() - t0, grau))
        log(f"Topologie Iteration {it}: Nachgiebigkeit {c:.6g} Nmm, Volumen {100 * vol:.1f} %, Änderung {change:.3f}, "
            f"Grauanteil {100 * grau:.0f} %, {time.time() - t0:.1f} s")
        if progress is not None:
            progress(it, c, vol, change, grau)
        if cancelled is not None:
            stop_ = cancelled()
            if stop_:                                    # Schleife endet; „beenden“ = Ergebnis übernehmen
                abbruch = "beenden" if stop_ == "beenden" else "abbrechen"
                break
        # Ende: Entwurf ändert sich kaum mehr, oder die Nachgiebigkeit steht (über STALL_ITER Iterationen < STALL,
        # Volumen am Ziel) – x pendelt dann nur noch auf flachen Stellen der Zielfunktion
        stalled = (it > STALL_ITER and abs(history[-1 - STALL_ITER][1] - c) < STALL * c and abs(vol - vf) < 0.005)
        if mb is not None:                               # Maximalbreite verletzt: noch nicht fertig
            stalled = stalled and mb["G"] <= MAXB_TOL
        if proj is not None:                             # β-Fortsetzung: verdoppeln bei Stillstand oder alle PROJ_STEP
            t_b = beta_it.setdefault(beta[0], it)
            stalled = stalled and it - t_b > STALL_ITER     # Stillstand nur innerhalb einer Stufe
            if beta[0] < PROJ_BETA_MAX[proj] and ((change < tol and it > t_b + 2) or stalled or it - t_b >= PROJ_STEP[proj]):
                beta[0] *= 2.0
                history_marke.append(it)
                continue
            if beta[0] < PROJ_BETA_MAX[proj]:           # Ende erst auf der letzten Stufe
                continue
        if ((change < tol and it > 2) or stalled) and (mb is None or mb["G"] <= MAXB_TOL):
            converged = True
            break
    if nan_meldung is not None:
        log("Topologie: " + nan_meldung)
        if not history:
            raise ValueError(nan_meldung)
        if results_ok:
            results = results_ok                         # Ergebnisse der letzten gültigen Iteration, nicht der entarteten
    x_lauf = x.copy()
    rho = quantize(phys(x))
    rho[fix] = 1.0
    abschluss = None
    if bester["x"] is not None:                          # Wandstärken: letzte Stufen kippen gelegentlich (GPU-Rauschen)
        x = bester["x"]
    if dil is not None:                                  # exakter Abschluss: Keime {x ≥ t} genau mit der Kugel gedehnt
        ijk_, n_ = gitter_index(voxel_mesh)
        rho, abschluss = _abschluss_mindest(x, fix, design, dil["Hm"], fert, vol_frac, vf, ijk_, n_)
    if leer is not None:
        rho[leer] = 0.0
    maximal = None
    if dil is not None and r_max is not None and fert is None:   # Maximalbreite garantiert (TO6, Doku 33): volle Kugeln
        ohne_ = fest_z if rolle is not None and not wand_gemeinsam else None   # der Form bekommen je eine Delle
        rho_m, maximal = _abschluss_maximal(voxel_mesh, x, abschluss["t"], fix, design, dil["Hm"], r_max, leer=leer,
                                            ohne=ohne_)
        maximal["volumen"] = float(np.sum((rho - rho_m) * vol_frac) / np.sum(vol_frac))
        if maximal["keime"]:
            from scipy import ndimage
            G_ = np.zeros(tuple(n_), dtype=bool)         # Lager und Lasten weiter verbunden? (wie _abschluss_mindest)
            np.logical_or.at(G_, tuple(ijk_.T), rho_m > 0.5)
            lab_, _ = ndimage.label(G_)
            maximal["verbunden"] = (not fix.any()) or len(np.unique(lab_[tuple(ijk_[fix].T)])) == 1
            if maximal["verbunden"] or not abschluss["verbunden"]:
                rho = rho_m
                log(f"Topologie: Maximalwandstärke – {maximal['keime']} Keime entfernt "
                    f"({100 * maximal['volumen']:.2f} % des Bauraums weniger), damit keine Stelle dicker ist als erlaubt"
                    + (f"; {maximal['rest']} Stellen nur aus festen Zellen bleiben" if maximal["rest"] else ""))
            else:
                log("Topologie: Maximalwandstärke – Dellen hätten den Lastpfad getrennt, Form ohne Dellen behalten")
    zus = None
    if rolle is None:                                    # Zusammenhang der Form (ab v5.3.5): lose Teile weg, Zerfall melden
        rho, zus = form_zusammenhang(voxel_mesh, rho, fix)
        if fert is not None and fert.druck is not None:    # TN1: entfernte lose Teile können diagonal tragende Zellen hinterlassen
            lose_ges = int(zus.get("lose_voxel", 0))
            for _ in range(6):
                rho, n_ue = fert.ueberhang_entfernen(rho)
                if not n_ue:
                    break
                rho, zus = form_zusammenhang(voxel_mesh, rho, fix)
                lose_ges += n_ue + int(zus.get("lose_voxel", 0))
                zus["lose_voxel"] = lose_ges
    out = {"density": rho, "x": x, "fixed": fix, "history": history, "results": results, "converged": converged,
           "volume_fraction": vf, "cases": cases, "objective": "steifigkeit", "sigma_allow": None,
           "cut_cache": cut_cache, "abgebrochen": abbruch, "nan_abbruch": nan_meldung, "zusammenhang": zus}
    if rolle is not None:                                # Baugruppe: Rollen und Bauraum-Volumen der Form
        out["rolle"] = rolle
        out["wand_gemeinsam"] = bool(wand_gemeinsam)
        out["volumen_bauraum"] = float(np.sum(rho * vol_frac) / max(float(np.sum(vol_frac)), 1e-300))
    if abbruch is not None:                              # Zwischenstand zum Fortsetzen (x vor der Wahl des besten Entwurfs)
        out["zustand"] = {"x": x_lauf, "it": history[-1][0], "history": list(history), "history_marke": list(history_marke),
                          "beta": beta[0], "beta_it": dict(beta_it), "bester": dict(bester), "oc_stand": dict(oc_stand),
                          "mb": None if mb is None else dict(mb), "n": n, "volume_fraction": vf}
    if any(b.get("schrumpfen") for c_ in cases for b in c_):   # Kontrollrechnung: schrumpfende Flächen auf der Form
        out["cases_bauraum"], out["cases"] = cases, form_faelle(cases, voxel_mesh, rho, h)
    if fert is not None:
        out["fertigung"] = {"text": fert.beschreibung(), "hinterschnitte": fert.hinterschnitte(rho),
                            "symmetrie": fert.symmetrieabweichung(rho), "extrusion": fert.extrusionsabweichung(rho),
                            "ohne_spiegel": fert.unsymmetrisch(), "muster": fert.musterabweichung(rho),
                            "ohne_partner": fert.ohne_partner, "ueberhang": fert.ueberhang_anteil(rho)}
    if proj is not None:
        out["projektion"] = {"art": proj, "beta": beta[0], "beta_wechsel": history_marke, "abschluss": abschluss,
                             "bester_entwurf": bester["it"]}
    if r_min is not None or r_max is not None:          # Nachweis der Wandstärken (Nachbarn fester Zellen ausgenommen)
        # Mindest-/Maximalwandstärke gilt auch an Lager-/Lastflächen (ab v4.2.21): ausgenommen sind nur die festen
        # Auflageschichten selbst (2 Voxel, Anschlussmaterial der Fläche) und die Umgebung schrumpfender Flächen; vor
        # v4.2.21 zählte auch die ganze Umgebung der Auflageschichten (Abstand R + 1 Voxel) nicht mit
        aus = fix | schrumpf_zone(voxel_mesh, cases, h, max(r_min or 0.0, r_max or 0.0) + 1.0)
        rho_w = rho
        if rolle is not None:                            # Baugruppe: leere Zellen nicht prüfen; getrennt: festes Teil leer
            aus = aus | leer
            if not wand_gemeinsam:
                rho_w = rho.copy()
                rho_w[fest_z] = 0.0
        w_ = wandstaerke_pruefen(voxel_mesh, rho_w, r_min, r_max, ausnahme=aus)
        out["wand"] = {"mindestbreite": mindestbreite, "maximalbreite": maximalbreite, "r_min": r_min, "r_max": r_max,
                       "duenn": w_["duenn"], "dick": w_["dick"], "G": None if mb is None else mb["G"],
                       "gmax": None if mb is None else mb["gmax"], "maximal_abschluss": maximal}
    return out


def optimize_stress(make_solver, voxel_mesh, bcs, h, sigma_allow, material, make_solver_shape=None, case_of_load=None,
                    max_iter=MAX_ITER, progress=None, log=print, cancelled=None, stage=None, cases=None,
                    filter_radius=FILTER_RADIUS, fertigung=None, mindestbreite=None, maximalbreite=None,
                    rolle=None, wand_gemeinsam=True, feste=None):
    """
    Baugruppen (TO2): rolle / wand_gemeinsam wie optimize, feste wie verify.
    Spannung: kleinstes Zielvolumen, dessen steifste Form (optimize) in der Kontrollrechnung (verify) in allen
    Lastfällen Von-Mises ≤ sigma_allow einhält – außerhalb der Lager- und Lastzonen (dort Einspannkanten mit
    theoretisch unendlicher Spannung). Bisektion über das Zielvolumen (SEARCH_START, höchstens SEARCH_STEPS Läufe,
    bis die Grenzen ≤ SEARCH_TOL auseinander liegen); jeder Lauf startet vom vorigen Entwurf.
    stage(text): Rückmeldung je Lauf. Rückgabe: dict wie optimize plus check (Kontrollrechnung der gewählten Form),
    surface, search [(Zielvolumen, größte Spannung, eingehalten)], objective „spannung“, sigma_allow, reached.
    """
    if not sigma_allow or sigma_allow <= 0:
        raise ValueError("zulässige Spannung > 0 nötig")
    lo, hi = None, None                      # lo: zu wenig Volumen (überschritten), hi: eingehalten
    best, search, x0, cut = None, [], None, None
    abbruch = None
    vf = SEARCH_START
    for step in range(SEARCH_STEPS):
        if stage is not None:
            stage(f"Lauf {step + 1}: Zielvolumen {100 * vf:.0f} %")
        o = optimize(make_solver, voxel_mesh, bcs, h, vf, max_iter=max_iter, progress=progress, log=log,
                     cancelled=cancelled, case_of_load=case_of_load, x0=x0, cut_cache=cut, cases=cases,
                     filter_radius=filter_radius, fertigung=fertigung, mindestbreite=mindestbreite,
                     maximalbreite=maximalbreite, rolle=rolle, wand_gemeinsam=wand_gemeinsam, projektion=False)
        cut, x0 = o["cut_cache"], o["x"]
        shape = density_surface(voxel_mesh, form_dichte(o))
        chk = verify(shape, voxel_mesh, o["cases"], material, h, make_solver_shape=make_solver_shape, feste=feste)
        smax = max((c["max_vm_outside"] for c in chk["cases"] if np.isfinite(c["max_vm_outside"])), default=np.inf)
        if (o.get("zusammenhang") or {}).get("zerfallen"):   # ab v5.3.5: zerfallene Form hält nichts ein
            smax = np.inf
        ok = smax <= sigma_allow
        search.append((vf, smax, ok))
        log(f"Topologie Spannung: Zielvolumen {100 * vf:.0f} % → größte Spannung {smax:.4g} MPa "
            f"({'eingehalten' if ok else 'überschritten'}, zul. {sigma_allow:g})")
        if ok:
            hi = vf
            best = (o, chk, shape)
        else:
            lo = vf
        if o.get("abgebrochen"):             # Abbruch/Beenden: Suche endet mit diesem Lauf (kein Fortsetzen bei Spannung)
            abbruch = o["abgebrochen"]
            break
        if hi is not None and lo is not None and hi - lo <= SEARCH_TOL:
            break
        if hi is None:                       # bisher immer überschritten: mehr Volumen
            if lo >= SEARCH_MAX - 1e-9:
                break
            vf = min(SEARCH_MAX, 0.5 * (lo + 1.0))
        elif lo is None:                     # bisher immer eingehalten: weniger Volumen
            vf = max(SEARCH_MIN, 0.5 * hi)
            if hi <= SEARCH_MIN + 1e-9:
                break
        else:
            vf = 0.5 * (lo + hi)
    reached = best is not None
    if not reached:                          # auch das größte Volumen hält die Spannung nicht ein
        best = (o, chk, shape)
    o, chk, shape = best
    chk, _, glatt = smoothed_check(shape, chk, voxel_mesh, o["cases"], material, h, make_solver_shape=make_solver_shape,
                                   objective="spannung", sigma_allow=sigma_allow, log=log, feste=feste)
    o.update({"objective": "spannung", "sigma_allow": float(sigma_allow), "check": chk, "surface": chk["surface"],
              "search": search, "reached": reached, "smoothing": glatt, "abgebrochen": abbruch})
    o.pop("zustand", None)                   # Fortsetzen nur bei Ziel Steifigkeit
    return o


def form_flaeche(face_mesh, voxel_mesh, density, h, level=0.5):
    """Fläche darf schrumpfen (ab v4.2.16): Teil der Lager-/Lastfläche, der auf der Form liegt – Flächenstücke (≤ ½ Voxel)
    deren nächste Zelle ρ ≥ level hat. Ohne diesen Zuschnitt bekamen dünne Splitter der Isofläche am Rand der Fläche in
    der Kontrollrechnung Flächenlast (Kragträger: 3,75 statt 0,29 mm, Doku 33). Rückgabe: Netz oder None (nichts übrig)."""
    from scipy.spatial import cKDTree
    fm = face_mesh.extract_surface() if not hasattr(face_mesh, "faces") else face_mesh
    fm = fm.triangulate().subdivide_adaptive(max_edge_len=0.5 * float(np.min(h)))
    cen = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    _, i = cKDTree(cen).query(np.asarray(fm.cell_centers().points, dtype=np.float64))
    keep = np.asarray(density)[i] >= level
    if not keep.any():
        return None
    return fm.extract_cells(np.flatnonzero(keep)).extract_surface().triangulate()


def form_faelle(cases, voxel_mesh, density, h):
    """Lastfälle für Kontrollrechnung und Nachrechnen der Form: Randbedingungen mit „Fläche darf schrumpfen“ als Kopie
    mit der Fläche auf der Form (form_flaeche); die Lasten bleiben voll (Kraft F/A auf die verbliebene Fläche, Druck auf
    gekrümmten Flächen im Solver auf die Resultierende der ganzen Fläche skaliert). Gleiche Randbedingung → gleiche Kopie."""
    kopie = {}
    out = []
    for c_ in cases:
        neu = []
        for bc in c_:
            if bc.get("schrumpfen") and bc.get("face_mesh") is not None:
                if id(bc) not in kopie:
                    fm = form_flaeche(bc["face_mesh"], voxel_mesh, density, h)
                    b2 = dict(bc)
                    if fm is not None:
                        b2["face_mesh"] = fm
                        b2["flaeche_voll"] = float(bc["face_mesh"].area)   # Druck auf ebener Fläche: F = p · A_voll
                        b2["face_mesh_voll"] = bc["face_mesh"]             # Druck auf gekrümmter Fläche: Resultierende
                    kopie[id(bc)] = b2
                neu.append(kopie[id(bc)])
            else:
                neu.append(bc)
        out.append(neu)
    return out


def form_dichte(out):
    """Dichte für die Form (Isofläche): bei Baugruppen (TO2) nur die Bauraum-Zellen – feste Teile kommen als ihr
    CAD-Netz in die Kontrollrechnung (verify(feste=…)), Sperrbereiche gar nicht."""
    rho = np.asarray(out["density"], dtype=np.float64)
    r = out.get("rolle")
    return rho if r is None else np.where(np.asarray(r) == ZELLE_OPT, rho, 0.0)


def kontakte_form(n_fest, h):
    """Verbund zwischen Form (Bauteil 0) und den festen Teilen 1…n in der Kontrollrechnung. Suchabstand eine
    Voxeldiagonale: die Isofläche endet an der Voxelgrenze, bis ½ Voxel neben der Oberfläche des festen Teils."""
    s = float(np.linalg.norm(np.asarray(h, dtype=np.float64)))
    return [{"part_a": 0, "part_b": k + 1, "type": KONTAKT_VERBUND, "search": s} for k in range(int(n_fest))]


def _feste_anker(feste):
    """Feste Teile als Pseudo-Lagerflächen (lose Stücke, Glättung: Form bleibt am festen Teil)."""
    return [{"type": "support", "face_mesh": m} for m, _ in (feste or [])]


def verify(shape, voxel_mesh, cases, material, h, make_solver_shape=None, exclude=STRESS_EXCLUDE, feste=None):
    """Kontrollrechnung der fertigen Form: Form (Isofläche) als CAD-Netz neu voxelisiert (gleiche Voxelgröße,
    Randzellen an der Formoberfläche) und je Lastfall normal gerechnet. feste (Baugruppe, TO2): Liste (Netz, Werkstoff)
    der festen Teile – werden mit voxelisiert und mit der Form verbunden (kontakte_form). Rückgabe: dict surface (Form mit Feldern
    „Von-Mises (MPa) LF k“, „Verschiebung (mm) LF k“, „Von-Mises max. (MPa)“, „Verschiebung max. (mm)“), voxel_mesh,
    cases [{max_vm, max_vm_outside (ab STRESS_EXCLUDE Voxel Abstand zu Lager-/Lastflächen), max_u}], near_bc
    (Punkte der Form näher an Lager-/Lastflächen)."""
    try:
        from src.geometry.voxelizer import create_voxel_mesh
        from src.physics.solver import WarpSolver
        from src.physics.field_mapping import VoxelFieldMapper
    except ImportError:
        from geometry.voxelizer import create_voxel_mesh
        from physics.solver import WarpSolver
        from physics.field_mapping import VoxelFieldMapper
    surf = shape.copy()
    loads = [b for c_ in cases for b in c_ if b.get("type") == "force"]
    feste = list(feste or [])
    surf, n_loose, detached = drop_loose_parts(surf, [b for b in cases[0] if b.get("type") != "force"]
                                               + _feste_anker(feste), h, loads)
    teile = [surf] + [m for m, _ in feste]
    comb = surf.copy()
    for m in teile[1:]:
        comb = comb + m
    ext = float(np.max(np.ptp(np.asarray(comb.points), axis=0)))
    res = max(8, int(round(ext / float(np.max(h)))))
    vox, pitch = create_voxel_mesh(comb, res, partial_cells=True, part_meshes=teile)
    mapper = VoxelFieldMapper(vox)
    P = np.asarray(surf.points, dtype=np.float64)
    near = np.zeros(len(P), dtype=bool)
    lim = float(exclude) * float(np.max(h)) + 0.5 * float(np.linalg.norm(h))
    for bc in cases[0] + [b for c_ in cases[1:] for b in c_ if b.get("type") == "force"]:
        fm = bc.get("face_mesh")
        if fm is None:
            continue
        fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
        near |= np.asarray(points_distance_to_mesh(fm.triangulate(), P)) <= lim
    out_cases = []
    vm_all, u_all = np.full(len(P), -np.inf), np.full(len(P), -np.inf)
    for k, bcs_k in enumerate(cases, start=1):
        sol = (make_solver_shape(vox, pitch, bcs_k, surf) if make_solver_shape is not None else
               WarpSolver(vox, bcs_k, material, pitch, use_cut_cells=True, cad_mesh=teile, cad_parts_meshes=teile,
                          contacts=kontakte_form(len(feste), h), part_materials=[None] + [m_ for _, m_ in feste]))
        r = sol.solve()
        f = mapper.interpolate(P, {"vm": np.asarray(r["nodal_stress_vm"]),
                                   "u": np.linalg.norm(np.asarray(r["displacements"]).reshape(-1, 3), axis=1)})
        vm, um = np.asarray(f["vm"], dtype=np.float64), np.asarray(f["u"], dtype=np.float64)
        surf.point_data[f"Von-Mises (MPa) LF {k}"] = vm
        surf.point_data[f"Verschiebung (mm) LF {k}"] = um
        vm_all, u_all = np.fmax(vm_all, vm), np.fmax(u_all, um)
        far = ~near & np.isfinite(vm)
        out_cases.append({"max_vm": float(np.nanmax(vm)), "max_vm_outside": float(np.max(vm[far])) if far.any() else
                          float("nan"), "max_u": float(np.nanmax(um)), "converged": bool(r.get("converged", True)),
                          "F_res": np.asarray(getattr(sol, "f_resultierende", np.zeros(3)), dtype=np.float64)})
    surf.point_data["Von-Mises max. (MPa)"] = vm_all
    surf.point_data["Verschiebung max. (mm)"] = u_all
    return {"surface": surf, "voxel_mesh": vox, "cases": out_cases, "near_bc": near, "loose_parts": n_loose,
            "loads_detached": detached}


def drop_loose_parts(surf, supports, h, loads=()):
    """Lose Teile der Form entfernen: zusammenhängende Flächenstücke ohne Verbindung (Abstand ≤ eine Voxeldiagonale,
    auch über andere Stücke) zu einer Lagerfläche. Ein loses Stück ist nicht gelagert – die Kontrollrechnung wurde damit singulär (T02 mit 640 Voxeln:
    1,5·10⁸ MPa, v3.15.1). Ohne Lagerflächen oder wenn kein Stück ein Lager berührt, bleibt die Form unverändert.
    Rückgabe (Fläche, Anzahl entfernter Stücke, Anzahl Lasten nur an entfernten Stücken – Last nicht mit einem Lager
    verbunden)."""
    if not surf.n_points or not supports:
        return surf, 0, 0
    con = surf.connectivity(extraction_mode="all")
    rid = np.asarray(con.point_data["RegionId"])
    n = int(rid.max()) + 1
    if n <= 1:
        return surf, 0, 0
    lim = float(np.linalg.norm(h))
    P = np.asarray(con.points, dtype=np.float64)

    def regions_at(bc):
        fm = bc.get("face_mesh")
        if fm is None:
            return None
        fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
        d = np.asarray(points_distance_to_mesh(fm.triangulate(), P))
        return np.unique(rid[d <= lim])
    touch = np.zeros(n, dtype=bool)
    for bc in supports:
        r_ = regions_at(bc)
        if r_ is not None:
            touch[r_] = True
    # Stücke, die näher als eine Voxeldiagonale beieinander liegen, hängen nach dem Neuvernetzen zusammen (T02, 50 %,
    # Auflösung 50: Lastzone 0,24 mm neben dem Rest) → verbunden über alle Ketten bis zu einem Lager
    from scipy.spatial import cKDTree
    trees = [cKDTree(P[rid == r]) for r in range(n)]
    near = np.zeros((n, n), dtype=bool)
    for a in range(n):
        for b in range(a + 1, n):
            small, big = (a, b) if trees[a].n <= trees[b].n else (b, a)
            d, _ = trees[big].query(trees[small].data, k=1, distance_upper_bound=lim)
            near[a, b] = near[b, a] = bool(np.isfinite(d).any())
    changed = True
    while changed:
        grow = touch | np.any(near[:, touch], axis=1)
        changed = bool((grow != touch).any())
        touch = grow
    if not touch.any() or touch.all():
        return surf, 0, 0
    detached = 0
    for bc in loads:
        r_ = regions_at(bc)
        if r_ is not None and len(r_) and not touch[r_].any():
            detached += 1
    keep = np.flatnonzero(touch)
    out = con.extract_points(np.isin(rid, keep), adjacent_cells=False)
    out = out.extract_surface(algorithm="dataset_surface").triangulate().clean()
    out.clear_data()
    return out, int(n - len(keep)), detached


def density_surface(voxel_mesh, density, level=0.5):
    """Form der Optimierung: geschlossene Isofläche der Dichte bei ρ = level. Die Dichte je Voxel liegt als Wert im
    Voxelmittelpunkt (Gitter der Mittelpunkte, außen eine Schicht mit 0) – die Fläche liegt so zwischen vollem und
    leerem Voxel, eine ein Voxel breite Strebe bleibt ein Voxel breit, und am Rand des Bauraums schließt die Fläche
    genau an dessen Außenfläche an. (Bis v3.13.3: Mittel der 8 Nachbarvoxel je Gitterpunkt – trug dünne Streben ab.)
    Rückgabe: PolyData (Dreiecke), z. B. für STL."""
    import pyvista as pv
    try:
        from src.physics.solver import get_voxel_spacing
    except ImportError:
        from physics.solver import get_voxel_spacing
    h = np.asarray(get_voxel_spacing(voxel_mesh), dtype=np.float64)
    pts = np.asarray(voxel_mesh.points, dtype=np.float64)
    o = pts.min(axis=0)
    centers = np.asarray(voxel_mesh.cell_centers().points, dtype=np.float64)
    ijk = np.rint((centers - o) / h - 0.5).astype(np.int64)
    n = ijk.max(axis=0) + 1
    C = np.zeros(tuple(n + 2))                          # eine leere Schicht rundum
    np.maximum.at(C, (ijk[:, 0] + 1, ijk[:, 1] + 1, ijk[:, 2] + 1), np.asarray(density, dtype=np.float64))
    img = pv.ImageData(dimensions=tuple(n + 2), spacing=tuple(h), origin=tuple(o - 0.5 * h))
    img.point_data["rho"] = C.ravel(order="F")
    surf = img.contour([level], scalars="rho")
    return surf.triangulate().clean() if surf.n_points else pv.PolyData()


def smooth_surface(surf, supports_loads, h, n_iter=SMOOTH_ITER, pass_band=SMOOTH_BAND, volume_fix=True):
    """Isofläche glätten (Taubin: Glättungs- und Gegenschritt, nahezu volumenerhaltend – dünne Streben magern nicht ab, anders
    als beim Laplace-Glätten). Punkte nahe an Lager-/Lastflächen (bis eine Voxeldiagonale) bleiben an ihrer Stelle, damit
    Lager und Lasten auf denselben Flächen liegen. Rückgabe: geglättete Fläche (Kopie)."""
    out = surf.smooth_taubin(n_iter=int(n_iter), pass_band=float(pass_band), normalize_coordinates=True,
                             non_manifold_smoothing=True)
    P0 = np.asarray(surf.points, dtype=np.float64)
    lim = float(np.linalg.norm(h))
    keep = np.zeros(len(P0), dtype=bool)
    for bc in supports_loads:
        fm = bc.get("face_mesh")
        if fm is None or bc.get("type") not in ("support", "force"):
            continue
        fm = fm.extract_surface() if not hasattr(fm, "faces") else fm
        keep |= np.asarray(points_distance_to_mesh(fm.triangulate(), P0)) <= lim
    P = np.asarray(out.points, dtype=np.float64).copy()
    P[keep] = P0[keep]
    out.points = P
    if volume_fix:                                           # Restschwund entlang der Normalen ausgleichen
        v0 = float(surf.volume)
        out = out.compute_normals(point_normals=True, cell_normals=False, auto_orient_normals=True, inplace=False)
        N = np.asarray(out.point_data["Normals"], dtype=np.float64)
        area = max(float(out.area), 1e-30)
        d = (v0 - float(out.volume)) / area
        P = np.asarray(out.points, dtype=np.float64) + d * N * (~keep)[:, None]
        out.points = P
        out.clear_data()
    return out


def smoothed_check(shape, chk, voxel_mesh, cases, material, h, make_solver_shape=None, objective="steifigkeit",
                   sigma_allow=None, log=print, feste=None):
    """Glättung mit Kontrollrechnung: die geglättete Form wird wie die ungeglättete nachgerechnet und nur übernommen, wenn
    sie nicht schlechter ist – Steifigkeit: Summe der größten Verschiebungen über die Lastfälle nicht größer; Spannung:
    größte Spannung außerhalb der Lager-/Lastzonen nicht größer (und, wo vorher eingehalten, weiter eingehalten).
    Rückgabe (chk, shape, info): info = dict(accepted, vorher, nachher, volumen_vorher, volumen_nachher, fehler)."""
    bcs_all = [b for c_ in cases for b in c_]
    info = {"accepted": False, "vorher": None, "nachher": None, "volumen_vorher": None, "volumen_nachher": None,
            "fehler": None}
    try:
        sm = smooth_surface(shape, bcs_all + _feste_anker(feste), h)
        if sm.n_open_edges != 0 or not sm.n_cells:
            info["fehler"] = f"geglättete Fläche nicht geschlossen ({sm.n_open_edges} offene Kanten)"
            return chk, shape, info
        chk2 = verify(sm, voxel_mesh, cases, material, h, make_solver_shape=make_solver_shape, feste=feste)
    except Exception as e:                                   # noqa: BLE001 – Glättung ist optional, Rohform bleibt
        info["fehler"] = str(e)
        return chk, shape, info

    def metric(c_):
        if objective == "spannung":
            return max((x["max_vm_outside"] for x in c_["cases"] if np.isfinite(x["max_vm_outside"])), default=np.inf)
        return float(sum(x["max_u"] for x in c_["cases"]))
    info.update(vorher=metric(chk), nachher=metric(chk2), volumen_vorher=float(shape.volume),
                volumen_nachher=float(sm.volume))
    better = info["nachher"] <= info["vorher"]
    if objective == "spannung" and sigma_allow:
        better = better and (info["vorher"] > sigma_allow or info["nachher"] <= sigma_allow)
    better = better and chk2["cases"] and all(x["converged"] for x in chk2["cases"])
    info["accepted"] = bool(better)
    log(f"Topologie Glättung: Kontrollrechnung {info['vorher']:.5g} → {info['nachher']:.5g} "
        f"({'als Form übernommen' if better else 'verworfen, ungeglättete Form bleibt'}), Volumen "
        f"{info['volumen_vorher']:.5g} → {info['volumen_nachher']:.5g} mm³")
    if better:
        return chk2, chk2["surface"], info
    return chk, shape, info
