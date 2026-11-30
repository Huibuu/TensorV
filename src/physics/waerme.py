"""Wärmerechnung im Modus Rapid (TR1, Doku 60 § 2.2, Doku 21 „Wärmerechnung im Modus Rapid“): stationäre Wärmeleitung auf dem Voxelnetz der
Mechanik, eigener kleiner skalarer Löser auf der GPU – der Mechanik-Löser bleibt unverändert.

Gleichung: −∇·(λ ∇T) = 0 im Bauteil, ein Freiheitsgrad (Temperatur) je Voxelknoten.

* Leitmatrix je Zelle K_e = λ · K̂ (trilineares Hexaeder, 8 × 8, ∫ ∇Nᵀ ∇N dV). Volle Zellen: K̂ exakt; Randzellen mit
  denselben 27 Integrationspunkten und Füllanteilen wie die Steifigkeit (`WarpSolver._gp_gewichte`) plus dieselbe
  Stabilisierung CUT_STAB · K̂ (Doku 47 „Integrationspunkte, Füllanteile“). Bauteile mit eigenem λ.
* Temperatur auf Fläche: liegen die Knoten an der Fläche auf ihr (ebene Fläche auf einer Gitterebene, ≥ 90 % wie beim
  Lager „Fest“), werden sie festgehalten (exakt); sonst wirkt ein großer Leitwert an den Punkten der echten CAD-Fläche
  (k = KOPPEL_ALPHA·λ·A/h, Interpolationsgewichte w der Zelle) – die Fläche ist die CAD-Fläche, nicht die Voxeltreppe.
* Konvektion: an den CAD-Flächenpunkten K += h·A·w wᵀ, f += h·T∞·A·w. Heizleistung / Wärmestromdichte: f += q·A·w
  (Heizleistung P gleichmäßig: q = P / A der Fläche). Die Flächenstücke (≤ 1 Voxel) werden je Zelle zusammengefasst
  (Fläche, flächengewichtetes Mittel der Gewichte w) wie die Federzeilen der Lager.
* Wärme zwischen Bauteilen über die Kopplungspunkte des Kontaktmodells (c_Ns, c_Nm, c_area):
  K += h·A_p·(N_s − N_m)(N_s − N_m)ᵀ. Verbund ideal (großer Leitwert, TR1); TR2: Kontakte mit „überträgt Wärme“ und Paare
  „nur Wärme“ (eigenes Kontaktmodell nur mit Kopplungspunkten) mit h_c aus dem Dialog, leer = ideal; Spalt bis zum
  Suchabstand überbrückt. Fugenauswertung (T beider Seiten, Sprung, Wärmestrom A → B) in `waermebilanz["fugen"]`.
* TR2: das Temperaturfeld wirkt in der Mechanik als Wärmedehnung (WarpSolver._waermelast_feld, Doku 47 „Temperaturfeld“).
* Lösung: CG mit Diagonal-Vorkonditionierer (float64, matrixfrei: Zellen- und Zeilen-Kernel, warp.optim.linear.cg mit
  CUDA-Graph), Abbruch relativ 1e-8. Speicher wenige Felder je Knoten. Gemessen (Doku 33 „TR1“): Kragbalken 1,07 Mio.
  Voxel 650 Iterationen in 1,2 s. Das Mehrgitter der Mechanik als Vorkonditionierer (K̂ ⊗ I₃, unverändert genutzt) brauchte
  zwar nur 10 Iterationen, aber Aufbau 1,4 s und 52 ms je Iteration (Flächenzeilen auf allen Ebenen) – nicht schneller,
  mehr Speicher; verworfen.

Ergebnis (Schlüssel wie TM2, praezise/waerme.FELDER): nodal_temperature (°C), nodal_delta_t (K gegen die
Bezugstemperatur), nodal_heat_flux (Betrag) und _x/_y/_z (W/m², −λ∇T je Zelle, auf die Knoten gemittelt mit dem
Füllanteil als Gewicht), nodal_temp_gradient (K/mm) und `waermebilanz` (gleiches Format wie postprocessing/waermebilanz).

* TM6: Strahlung an die Umgebung (ε, T∞): wie die Konvektion an den CAD-Flächenpunkten, aber mit dem linearisierten Leitwert
  h_r = ε·σ·(T² + T∞²)·(T + T∞) (Kelvin, σ = 5,670e-11 mW/(mm²·K⁴)); die Rechnung wird wiederholt, bis sich die
  Wandtemperaturen um weniger als STRAHL_TOL (0,1 K) ändern, höchstens STRAHL_MAXRUNDEN (20) Runden (mit Dämpfung, wenn die
  Änderung nicht kleiner wird); sonst Warnung. Warmstart der CG-Lösung, Zellmatrizen unverändert.
  Wärmequelle im Bauteil (W je Bauteil): f += q·∫N dV mit q = P / V und V = Σ Füllanteil·Zellvolumen (gleiche Füllanteile wie
  die Leitmatrix); die Summe der Knotenlasten ist genau P.
  Werkstoffgrenze T_max je Bauteil: größte Temperatur der Knoten im Bauteil über T_max → `waermebilanz["grenzen"]` und
  Warnung (Ort im Rahmen des Gitters; das Hauptfenster rechnet ins Modellsystem).

Einheiten intern mm-N-s-mW (Doku 60 § 3): λ in mW/(mm·K) (Zahl wie W/(m·K)), h mW/(mm²·K), q mW/mm², P mW.
"""
import time

import numpy as np
import warp as wp

try:
    from src.bc_arten import Art, schritt_faktor
except ImportError:                                   # pragma: no cover – Aufruf ohne Paketpfad
    from bc_arten import Art, schritt_faktor
try:
    from src.postprocessing.waermebilanz import TEMP_BAUTEIL, flaechen_anzeige, halten_anzeige
except ImportError:                                   # pragma: no cover
    from postprocessing.waermebilanz import TEMP_BAUTEIL, flaechen_anzeige, halten_anzeige

KOPPEL_ALPHA = 100.0          # großer Leitwert (Temperaturfläche, Verbund): k = α·λ·A/h – entspricht einer Schicht h/α
TOL = 1e-8                    # relativer Abbruch der CG-Iteration
MAXITER = 100_000
PRUEF_ALLE = 25               # Konvergenz alle n Iterationen prüfen (Synchronisation mit der GPU)
FLAECHE_KANTE = 1.0           # Flächenstücke ≤ 1 Voxel (wie die Federzeilen der Lager, WarpSolver._support_rows)
FLUSS_ZU_W_M2 = 1000.0        # mW/mm² → W/m²
MW_ZU_W = 1e-3
STEFAN_BOLTZMANN = 5.670e-11  # mW/(mm²·K⁴)
STRAHL_TOL = 0.1              # K: Wandtemperaturen ändern sich zwischen zwei Runden um weniger (TM6)
STRAHL_MAXRUNDEN = 20
ART_TEXT = {Art.TEMP_FLAECHE: "Temperatur", Art.KONVEKTION: "Konvektion", Art.WAERMESTROM: "Heizleistung",
            Art.WAERMESTROMDICHTE: "Wärmestromdichte", Art.STRAHLUNG: "Strahlung"}
# HEXA8-Reihenfolge wie WarpSolver.cells: (0,0,0),(1,0,0),(1,1,0),(0,1,0),(0,0,1),(1,0,1),(1,1,1),(0,1,1)
_HEX = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]])
_GP3 = np.array([-np.sqrt(0.6), 0.0, np.sqrt(0.6)])
_GW3 = np.array([5.0 / 9.0, 8.0 / 9.0, 5.0 / 9.0])


class WaermeFehler(ValueError):
    """Eingabe, mit der sich die Temperatur nicht berechnen lässt (Text für den Anwender)."""


# ---------------------------------------------------------------------------------------------- Elementgrößen
def _grad_N(xi, eta, zeta, h):
    """∂N/∂x (3 × 8) des trilinearen Hexaeders am Punkt (ξ, η, ζ) ∈ [−1, 1]³, Kantenlängen h."""
    s = 2.0 * _HEX - 1.0
    g = np.empty((3, 8))
    g[0] = 0.125 * s[:, 0] * (1 + s[:, 1] * eta) * (1 + s[:, 2] * zeta) * 2.0 / h[0]
    g[1] = 0.125 * s[:, 1] * (1 + s[:, 0] * xi) * (1 + s[:, 2] * zeta) * 2.0 / h[1]
    g[2] = 0.125 * s[:, 2] * (1 + s[:, 0] * xi) * (1 + s[:, 1] * eta) * 2.0 / h[2]
    return g


def punkt_matrizen(h):
    """Beitrag je Integrationspunkt (27, 8, 8) = w_g·detJ·∇N_gᵀ∇N_g für λ = 1, Reihenfolge der Punkte wie
    get_gauss27_data / cell_gp_mask (i über ξ, j über η, k über ζ). Summe = volle Zellmatrix (exakt)."""
    h = np.broadcast_to(np.asarray(h, float), (3,))
    detJ = float(np.prod(h)) / 8.0
    A = []
    for i in range(3):
        for j in range(3):
            for k in range(3):
                g = _grad_N(_GP3[i], _GP3[j], _GP3[k], h)
                A.append(_GW3[i] * _GW3[j] * _GW3[k] * detJ * g.T @ g)
    return np.stack(A)


def mitten_gradient(h):
    """∂N/∂x in der Zellmitte (3 × 8): Gradient einer trilinearen Temperatur im Mittel der Zelle."""
    return _grad_N(0.0, 0.0, 0.0, np.broadcast_to(np.asarray(h, float), (3,)))


def form8(loc):
    """Trilineare Gewichte (R, 8) an lokalen Koordinaten loc ∈ [0, 1]³ (HEXA8-Reihenfolge)."""
    loc = np.asarray(loc, float)
    x, y, z = loc[:, 0], loc[:, 1], loc[:, 2]
    mx, my, mz = 1.0 - x, 1.0 - y, 1.0 - z
    out = np.empty((len(loc), 8))
    for i, (a, b, c) in enumerate(_HEX):                  # gleiche Multiplikationsreihenfolge wie np.prod über x, y, z
        out[:, i] = ((x if a else mx) * (y if b else my)) * (z if c else mz)
    return out


def _gp_gewicht27():
    """Gauß-Gewichte der 27 Punkte (Summe 8), Reihenfolge wie punkt_matrizen."""
    return np.array([_GW3[i] * _GW3[j] * _GW3[k] for i in range(3) for j in range(3) for k in range(3)])


# ---------------------------------------------------------------------------------------------- GPU-Kernel
_vec8d = wp.types.vector(length=8, dtype=wp.float64)


@wp.kernel
def _zellen_kernel(cells: wp.array2d(dtype=wp.int32), lam: wp.array(dtype=wp.float64), pat: wp.array(dtype=wp.int32),
                   K: wp.array3d(dtype=wp.float64), x: wp.array(dtype=wp.float64), y: wp.array(dtype=wp.float64)):
    e = wp.tid()
    p = pat[e]
    l = lam[e]
    ue = _vec8d()
    for j in range(8):
        ue[j] = x[cells[e, j]]
    for i in range(8):
        s = wp.float64(0.0)
        for j in range(8):
            s += K[p, i, j] * ue[j]
        wp.atomic_add(y, cells[e, i], l * s)


@wp.kernel
def _zeilen_kernel(nodes: wp.array2d(dtype=wp.int32), w: wp.array2d(dtype=wp.float64), k: wp.array(dtype=wp.float64),
                   m: int, x: wp.array(dtype=wp.float64), y: wp.array(dtype=wp.float64)):
    r = wp.tid()
    t = wp.float64(0.0)
    for j in range(m):
        t += w[r, j] * x[nodes[r, j]]
    t = t * k[r]
    for j in range(m):
        wp.atomic_add(y, nodes[r, j], t * w[r, j])


@wp.kernel
def _maskieren_kernel(x: wp.array(dtype=wp.float64), fest: wp.array(dtype=wp.int32), out: wp.array(dtype=wp.float64)):
    i = wp.tid()
    if fest[i] != 0:
        out[i] = wp.float64(0.0)
    else:
        out[i] = x[i]


@wp.kernel
def _kombinieren_kernel(Ax: wp.array(dtype=wp.float64), x: wp.array(dtype=wp.float64), fest: wp.array(dtype=wp.int32),
                        y: wp.array(dtype=wp.float64), z: wp.array(dtype=wp.float64), alpha: wp.float64,
                        beta: wp.float64):
    i = wp.tid()
    v = Ax[i]
    if fest[i] != 0:
        v = x[i]
    if beta == wp.float64(0.0):
        z[i] = alpha * v
    else:
        z[i] = alpha * v + beta * y[i]


@wp.kernel
def _jacobi_kernel(x: wp.array(dtype=wp.float64), inv_d: wp.array(dtype=wp.float64), y: wp.array(dtype=wp.float64),
                   z: wp.array(dtype=wp.float64), alpha: wp.float64, beta: wp.float64):
    i = wp.tid()
    if beta == wp.float64(0.0):
        z[i] = alpha * inv_d[i] * x[i]
    else:
        z[i] = alpha * inv_d[i] * x[i] + beta * y[i]


# ---------------------------------------------------------------------------------------------- Eingaben
def strahl_leitwert(T, t_u, eps):
    """Linearisierter Strahlungs-Leitwert h_r = ε·σ·(T² + T∞²)·(T + T∞) in mW/(mm²·K) (Temperaturen in °C, Kelvin
    intern); q = h_r·(T − T∞) = ε·σ·(T_K⁴ − T∞_K⁴)."""
    tk, uk = np.asarray(T, float) + 273.15, float(t_u) + 273.15
    return float(eps) * STEFAN_BOLTZMANN * (tk ** 2 + uk ** 2) * (tk + uk)


def schritt_faktoren(bcs, schritt, n_schritte, quellen=False):
    """TR2: Faktoren der wirksamen Wärme-Randbedingungen im Lastschritt `schritt` (Tupel; alle 0 = keine Wärmelast).
    TM6: `quellen` = es gibt Wärmequellen im Bauteil – ihr Faktor (nur im letzten Schritt 1) steht am Ende des Tupels."""
    n = max(int(n_schritte), 1)
    fak = [float(schritt_faktor(bc, int(schritt), n)) for bc in bcs or []
           if bc.get("type") == "thermal" and bc.get("active", True)]
    if quellen:
        fak.append(1.0 if int(schritt) == n else 0.0)
    return tuple(fak)


def wirksame_werte(bcs, bezug, n_schritte, schritt=None):
    """Wirksame Wärme-Randbedingungen (Wert des Lastfalls steht schon in bc["value"]) mit dem Faktor des Lastschritts
    `schritt` (Standard: letzter, wie praezise/waerme.werte_im_lastfall): [(bc, Art, Wert intern, T∞ oder None)].
    Temperatur und Umgebungstemperatur: T_Bezug + f·(T − T_Bezug); Wärmestrom: f·Wert; h bleibt. Wärmestrom 0 = aus."""
    out = []
    n = max(int(n_schritte), 1)
    k = n if schritt is None else int(schritt)
    for bc in bcs or []:
        if bc.get("type") != "thermal" or not bc.get("active", True):
            continue
        a = Art(bc.get("art"))
        f = schritt_faktor(bc, k, n)
        v = float(bc.get("value") or 0.0)
        t_u = None
        if a == Art.TEMP_FLAECHE:
            v = bezug + f * (v - bezug)
        elif a in (Art.KONVEKTION, Art.STRAHLUNG):       # Konvektion: v = h, Strahlung (TM6): v = Emissionsgrad ε
            if v <= 0.0:
                continue
            t_u = float(bc.get("t_umgebung", bezug))
            t_u = bezug + f * (t_u - bezug)
        else:
            v = f * v
            if v == 0.0:
                continue
        out.append((bc, a, v, t_u))
    return out


# ---------------------------------------------------------------------------------------------- Löser
class WaermeRapid:
    """Stationäre Wärmeleitung auf dem Voxelnetz eines WarpSolver (nach Randzellen und Kontaktgeometrie).

    solver   : WarpSolver (h, part_mats mit "lam", cell_part, _surface_triangles, _bc_parts, _gp_gewichte, cut_frac)
    cells    : (n_zellen, 8) Knoten je Zelle in HEXA8-Reihenfolge; node_part: Bauteil je Knoten
    cell_gp_mask : Integrationspunkte im Material je Zelle (Bitmaske wie die Steifigkeit)
    mapper   : VoxelFieldMapper des Netzes (Flächenpunkte → Zelle, lokale Koordinaten)
    cm       : ContactModel der Mechanik oder None (Verbund ideal; TR2: übrige Kontakte mit „überträgt Wärme“, h_c)
    cm_waerme: ContactModel der Paare „nur Wärme“ (TR2, nur Kopplungspunkte) oder None
    """

    def __init__(self, solver, cells, node_part, cell_gp_mask, mapper, cm=None, bezug=23.0, n_schritte=1,
                 cm_waerme=None):
        self.s, self.cells, self.node_part, self.mask = solver, np.asarray(cells), np.asarray(node_part), cell_gp_mask
        self.mapper, self.cm, self.bezug, self.n_schritte = mapper, cm, float(bezug), int(n_schritte)
        self.cm_waerme = cm_waerme
        self.h = np.asarray(solver.h, float)
        self.n = int(solver.voxel_mesh.n_points)
        self.info = {}
        self.teile = np.nonzero(np.bincount(np.asarray(solver.cell_part), minlength=1) > 0)[0].tolist()

    def _name(self, p):
        """Name des Bauteils p für Meldungen (Hauptfenster setzt `waerme_namen`, sonst „Bauteil n“)."""
        namen = list(getattr(self.s, "waerme_namen", None) or [])
        return namen[p] if 0 <= p < len(namen) and namen[p] else f"Bauteil {p + 1}"

    # -------------------------------------------------------------- Prüfungen
    def _lam_teile(self):
        lam, fehlt = [], []
        for p, m in enumerate(self.s.part_mats):
            v = m.get("lam")
            if v is None or not np.isfinite(v) or v <= 0.0:
                fehlt.append(p)
                lam.append(0.0)
            else:
                lam.append(float(v))
        fehlt = [p for p in fehlt if p in self.teile]
        if fehlt:
            namen = ", ".join(f"„{self._name(p)}“ (Werkstoff „{self.s.part_mats[p].get('name') or 'Standardwerkstoff'}“)"
                              for p in fehlt)
            raise WaermeFehler(f"{namen}: Der Werkstoff hat keine Wärmeleitfähigkeit λ – ohne sie lässt sich die Temperatur "
                               "nicht berechnen. Abhilfe: im Werkstoff die Wärmeleitfähigkeit eintragen (z. B. Stahl "
                               "54 W/(m·K)) oder einen Werkstoff aus der Bibliothek wählen.")
        return np.asarray(lam, float)

    def _inseln(self, verbund_paare):
        wurzel = list(range(len(self.s.part_mats)))

        def w(i):
            while wurzel[i] != i:
                wurzel[i] = wurzel[wurzel[i]]
                i = wurzel[i]
            return i
        for a, b in verbund_paare:
            wurzel[w(a)] = w(b)
        gruppen = {}
        for p in self.teile:
            gruppen.setdefault(w(p), set()).add(p)
        return list(gruppen.values())

    # -------------------------------------------------------------- Flächenpunkte
    def _flaechenpunkte(self, bc):
        """Punkte der echten CAD-Fläche, je Zelle zusammengefasst: (Zelle (C,), Knoten (C, 8), Gewichte (C, 8),
        Fläche (C,), Bauteil (C,)) oder None. Gewichte = flächengewichtetes Mittel der Ansatzfunktionen an den
        Flächenstücken der Zelle (Σ = 1; ∫ q·N dA exakt bis auf die Unterteilung)."""
        s, m = self.s, self.mapper
        c, _n, a = s._surface_triangles(bc, orient=False, edge=FLAECHE_KANTE)
        parts = s._bc_parts(bc) if s.multi else None
        cell, loc, dist = m.locate(c, parts[0] if parts and len(parts) == 1 else None)
        ok = (cell >= 0) & (dist <= 0.6 * float(np.max(self.h)))
        if not np.any(ok):
            return None
        cell = np.asarray(m.cell_ids)[cell[ok]]
        N, a = form8(loc[ok]), a[ok]
        uc, inv = np.unique(cell, return_inverse=True)
        inv = inv.ravel()
        A_ = np.bincount(inv, weights=a, minlength=len(uc))
        W = np.stack([np.bincount(inv, weights=a * N[:, k], minlength=len(uc)) for k in range(8)], axis=1)
        W /= np.maximum(A_, 1e-300)[:, None]
        return uc, self.cells[uc], W, A_, np.asarray(s.cell_part)[uc]

    def _band(self, bc):
        """Knoten an der Fläche (Abstand < 0,6 Voxel, nur eigene Bauteile) und Anteil, der auf der Fläche liegt –
        gleiche Auswahl wie das Lager „Fest“ (WarpSolver.solve, Zweig support)."""
        try:
            from src.physics.solver import points_distance_to_mesh
        except ImportError:                           # pragma: no cover
            from physics.solver import points_distance_to_mesh
        s = self.s
        fb = np.array(bc["face_mesh"].bounds, dtype=np.float64).reshape(3, 2)
        tol = s.L * 0.6 + 1e-9
        pts = s.voxel_mesh.points
        cand = np.where(np.all((pts >= fb[:, 0] - tol) & (pts <= fb[:, 1] + tol), axis=1))[0]
        parts = s._bc_parts(bc) if s.multi else None
        if parts is not None and len(cand):
            cand = cand[np.isin(self.node_part[cand], parts)]
        cand = cand[self.benutzt[cand]] if len(cand) else cand
        if not len(cand):
            return cand, 0.0
        d = points_distance_to_mesh(bc["face_mesh"], pts[cand])
        sel = d < s.L * 0.6
        auf = float(np.mean(d[sel] < 0.05 * float(np.min(self.h)))) if np.any(sel) else 0.0
        return cand[sel], auf

    # -------------------------------------------------------------- Wärme zwischen Bauteilen
    def _kopplungen(self, lam_p, hmin):
        """Zeilen der Wärme zwischen Bauteilen über die Kopplungspunkte der Kontaktmodelle (c_Ns, c_Nm, c_area):
        K += k·(N_s − N_m)(N_s − N_m)ᵀ mit k = h·A_p.
        * Verbund (TR1): ideal, k = KOPPEL_ALPHA·λ_h·A/h (λ_h harmonisches Mittel beider Seiten).
        * TR2: Kontakte mit „überträgt Wärme“ (Projekt `waerme` nicht False) und Paare „nur Wärme“: h = h_c aus dem
          Dialog (mW/(mm²·K)), leer = ideal; h_c höchstens ideal. Nur Punkte, deren Gegenpunkt im Suchabstand liegt
          (Spalt bis Suchabstand wird überbrückt wie ADJUST/POSITION TOLERANCE in Exact, Doku 60 § 7); offene Punkte des
          großen Gleitens (nicht gepaart) leiten nicht. Ausgewertet wird die Anfangsgeometrie (einseitige Kopplung).
        Rückgabe: Knoten (R, 16), Gewichte (R, 16), Leitwert (R,), Fläche (R,), Paare [(a, b)], Fugen [dict]."""
        try:
            from src.physics.contact import BONDED, NUR_WAERME
        except ImportError:                           # pragma: no cover
            from physics.contact import BONDED, NUR_WAERME
        s, cells = self.s, self.cells
        nd_l, w_l, k_l, a_l = [], [], [], []
        paare, fugen = set(), []
        zeile = 0
        n_verbund = n_kontakt = 0
        for cm, quelle in ((self.cm, list(getattr(s, "contacts", None) or [])),
                           (self.cm_waerme, list(getattr(s, "waerme_kontakte", None) or []))):
            if cm is None:
                continue
            G = int(getattr(cm, "n_coupling", 0) or 0)
            pdef = np.asarray(cm.c_pdef, dtype=np.int64) if G else np.zeros(0, np.int64)
            for di, d in enumerate(cm.defs):
                c = quelle[d["index"]] if 0 <= int(d["index"]) < len(quelle) else {}
                typ = d["type"]
                a_, b_ = int(c.get("part_a", d["slave"])), int(c.get("part_b", d["master"]))
                if typ != BONDED and typ != NUR_WAERME and c.get("waerme", True) is False:
                    continue                                       # Kontakt ohne Wärmeübergang (Dialog)
                sel = np.nonzero(pdef == di)[0]
                if len(sel) and typ != BONDED:
                    such = float(d.get("search") or np.inf)
                    gep = np.asarray(getattr(cm, "c_gepaart", np.ones(G, bool)), bool)[sel]
                    sel = sel[gep & (np.asarray(cm.c_g0, float)[sel] <= such)]
                if len(sel):
                    es, em = np.asarray(cm.c_es)[sel], np.asarray(cm.c_em)[sel]
                    sel = sel[(es >= 0) & (em >= 0)]
                if not len(sel):
                    if typ != BONDED:                  # WB1 (N77): Bauteilnamen statt „Bauteil n“
                        s._warn("hinweis", f"Wärmeübergang ohne Fuge („{self._name(a_)}“/„{self._name(b_)}“)",
                                f"Wärmeübergang „{self._name(a_)}“ ↔ „{self._name(b_)}“: die Flächen liegen sich nirgends im "
                                "Suchabstand gegenüber – über diese Fuge fließt keine Wärme. Abhilfe: Suchabstand "
                                "vergrößern (Spalt größer?) oder die Flächen prüfen.")
                    continue
                sl, ma = int(d["slave"]), int(d["master"])
                lam_h = 2.0 * lam_p[sl] * lam_p[ma] / max(lam_p[sl] + lam_p[ma], 1e-30)
                ideal = KOPPEL_ALPHA * lam_h / hmin
                h_c = None if typ == BONDED else c.get("h_c")
                h_c = None if h_c in (None, "") else float(h_c)
                h_eff = ideal if h_c is None else min(h_c, ideal)
                A = np.asarray(cm.c_area, float)[sel]
                es, em = np.asarray(cm.c_es)[sel], np.asarray(cm.c_em)[sel]
                nd_l.append(np.concatenate([cells[es], cells[em]], axis=1))
                w_l.append(np.concatenate([np.asarray(cm.c_Ns)[sel], -np.asarray(cm.c_Nm)[sel]], axis=1))
                k_l.append(h_eff * A)
                a_l.append(A)
                paare.add((sl, ma))
                if typ == BONDED:
                    n_verbund += len(sel)
                else:
                    n_kontakt += len(sel)
                    fugen.append(dict(name=f"„{self._name(a_)}“ ↔ „{self._name(b_)}“", teil_a=a_, teil_b=b_, art=typ,
                                      h_c=h_c, slave=sl, zeilen=(zeile, zeile + len(sel))))
                zeile += len(sel)
        self.info["verbund_punkte"] = int(n_verbund)
        self.info["kontakt_punkte"] = int(n_kontakt)
        if not nd_l:
            return (np.zeros((0, 16), np.int64), np.zeros((0, 16)), np.zeros(0), np.zeros(0), [], [])
        return (np.concatenate(nd_l), np.concatenate(w_l), np.concatenate(k_l), np.concatenate(a_l),
                sorted(paare), fugen)

    def _fugen(self, fugen, v_nodes, v_w, v_k, v_a, T):
        """Fugenauswertung wie TM3 (praezise/waerme): je Paar mittlere Temperatur beider Seiten (flächengewichtet an
        den Kopplungspunkten), Sprung T_A − T_B und Wärmestrom von A nach B = Σ k·(T_s − T_m) (exakt der Strom der
        Kopplungszeilen)."""
        out = []
        for fu in fugen:
            a0, a1 = fu["zeilen"]
            nd, w, k, A = v_nodes[a0:a1], v_w[a0:a1], v_k[a0:a1], v_a[a0:a1]
            Ts = np.einsum("rj,rj->r", w[:, :8], T[nd[:, :8]])
            Tm = -np.einsum("rj,rj->r", w[:, 8:], T[nd[:, 8:]])
            A_ = float(A.sum())
            t_s, t_m = float((A * Ts).sum()) / A_, float((A * Tm).sum()) / A_
            strom = float((k * (Ts - Tm)).sum())                       # mW, Kontaktseite → Gegenseite
            if fu["slave"] == fu["teil_a"]:
                t_a, t_b = t_s, t_m
            else:
                t_a, t_b, strom = t_m, t_s, -strom
            out.append(dict(anzeige=f"Fuge {fu['name']}", teil_a=int(fu["teil_a"]), teil_b=int(fu["teil_b"]),
                            name_a=self._name(int(fu["teil_a"])), name_b=self._name(int(fu["teil_b"])),   # WB1 (N77)
                            art=fu["art"], h_c_w_m2k=None if fu["h_c"] is None else 1000.0 * float(fu["h_c"]),
                            t_a=t_a, t_b=t_b, sprung_k=t_a - t_b, watt=MW_ZU_W * strom, watt_fluss=MW_ZU_W * strom,
                            methode="Kopplungspunkte", inhalt_mm2=A_))
        return out

    # -------------------------------------------------------------- Aufbau
    def _zellmatrizen(self, lam_p):
        """Zellmatrix-Muster: K[0] = volle Zelle, K[1:] = Randzellen-Muster (Füllanteile); Muster je Zelle; λ je Zelle."""
        s = self.s
        A = punkt_matrizen(self.h)                                      # (27, 8, 8)
        K_voll = A.sum(axis=0)
        n_c = len(self.cells)
        pat = np.zeros(n_c, dtype=np.int32)
        teil = np.asarray(self.mask) != (1 << 27) - 1
        cf = getattr(s, "cut_frac", None)
        if cf is not None and len(cf[0]):
            teil[np.asarray(cf[0])] = True
        sel = np.nonzero(teil)[0]
        K = K_voll[None]
        self.vf = np.ones(n_c)                                          # Füllanteil je Zelle (Gewicht der Knotenmittel)
        if len(sel):
            try:
                from src.physics.solver import CUT_STAB, CUT_LEVELS
            except ImportError:                       # pragma: no cover
                from physics.solver import CUT_STAB, CUT_LEVELS
            gw = s._gp_gewichte(sel, self.mask)                         # (M, 27) Stufen 0 … 1 je Integrationspunkt
            stufe = np.rint(gw * CUT_LEVELS).astype(np.int64)
            schl = stufe @ (CUT_LEVELS + 1) ** np.arange(27, dtype=np.int64)    # Basis 5, 27 Ziffern < 2⁶³
            _u, erst, inv = np.unique(schl, return_index=True, return_inverse=True)
            inv = inv.ravel()
            muster = stufe[erst].astype(np.float64) / CUT_LEVELS
            Km = np.einsum("pg,gij->pij", muster, A) + CUT_STAB * K_voll[None]   # wie die Steifigkeit der Randzellen
            K = np.concatenate([K, Km])
            pat[sel] = 1 + inv.astype(np.int32)
            self.vf[sel] = np.maximum((muster @ _gp_gewicht27() / 8.0)[inv], 1e-6)
        lam_c = lam_p[np.asarray(s.cell_part)]
        return K, pat, lam_c

    def rechne(self, bcs, schritt=None):
        """Wärmerechnung mit den Wärme-Randbedingungen `bcs` (Typ "thermal", Werte des Lastfalls) im Lastschritt `schritt`
        (Standard: letzter). Rückgabe: dict der Ergebnisfelder (Schlüssel wie TM2) samt `waermebilanz` (TR2: mit `fugen`);
        WaermeFehler bei unbrauchbarer Eingabe."""
        t0 = time.time()
        s, cells, n = self.s, self.cells, self.n
        lam_p = self._lam_teile()
        rbs = wirksame_werte(bcs, self.bezug, self.n_schritte, schritt)
        self.benutzt = np.zeros(n, dtype=bool)
        self.benutzt[cells.ravel()] = True
        K, pat, lam_c = self._zellmatrizen(lam_p)
        t_zellen = time.time()
        hmin = float(np.min(self.h))

        # Flächenzeilen (8 Knoten je Zelle mit Fläche, Gewichte w, Leitwert k, Zielwert): Konvektion, Temperatur an der
        # echten Fläche; Verbundzeilen (16 Knoten) zwischen Bauteilen
        b_nodes, b_w, b_k, b_ziel = [], [], [], []
        f = np.zeros(n)
        fest = np.zeros(n, dtype=bool)
        T_fest = np.zeros(n)
        eintraege = []
        flaechen_pkt = []
        gehalten = set()

        def zeilen(nodes8, w8, k, ziel):
            start = sum(len(x) for x in b_k)
            b_nodes.append(nodes8)
            b_w.append(w8)
            b_k.append(np.asarray(k, float))
            b_ziel.append(np.broadcast_to(np.asarray(ziel, float), (len(k),)).copy())
            return (start, start + len(k))

        for i, (bc, art, v, t_u) in enumerate(rbs):
            name = bc.get("display") or ART_TEXT[art]
            e = dict(index=i, schluessel=bc.get("key", ""), anzeige=name, art=art.value, inhalt=0.0, zeilen=None,
                     knoten=None)
            fp = self._flaechenpunkte(bc)
            if fp is None:
                s._warn("warnung", "Wärme-Randbedingung ignoriert",
                        f"{s._bc_label(bc)}: Die Fläche liegt nicht am Voxelnetz – die Wärme-Randbedingung wurde nicht "
                        "aufgebracht.", bc)
                eintraege.append(e)
                continue
            _zelle, nd8, w8, a, tp = fp
            A_ges = float(a.sum())
            e["inhalt"] = A_ges
            if not bc.get("luft_standard"):                   # WB1 (N74): Bilanzzeile nennt das Bauteil der Fläche
                e["anzeige"] = flaechen_anzeige(ART_TEXT[art], name, [self._name(int(p)) for p in np.unique(tp)])
            flaechen_pkt.append((nd8, w8, tp))                # WR1: Punkte der CAD-Fläche für die Werkstoffgrenze
            if art == Art.KONVEKTION:
                e["zeilen"] = zeilen(nd8, w8, v * a, t_u)
                gehalten |= set(np.unique(tp).tolist())
            elif art == Art.STRAHLUNG:                # TM6: Leitwert wird je Runde neu gesetzt (zuerst bei T∞)
                e["zeilen"] = zeilen(nd8, w8, strahl_leitwert(t_u, t_u, v) * a, t_u)
                e.update(eps=float(v), t_u=float(t_u), a=a)
                gehalten |= set(np.unique(tp).tolist())
            elif art == Art.TEMP_FLAECHE:
                band, auf = self._band(bc)
                if len(band) and auf >= 0.9:          # Knoten liegen auf der Fläche: exakt festhalten
                    neu = band[~fest[band]]
                    fest[neu] = True
                    T_fest[neu] = v
                    e["knoten"] = neu
                else:                                 # echte (gekrümmte/schräge) Fläche: großer Leitwert an den Punkten
                    e["zeilen"] = zeilen(nd8, w8, KOPPEL_ALPHA * lam_p[tp] * a / hmin, v)
                gehalten |= set(np.unique(tp).tolist())
            else:
                q = v / A_ges if art == Art.WAERMESTROM else v
                e["q"] = q
                f += np.bincount(nd8.ravel(), weights=(w8 * (q * a)[:, None]).ravel(), minlength=n)
            eintraege.append(e)
        # TM6: Wärmequellen im Bauteil (nur im letzten Lastschritt, wie die übrigen Wärme-Randbedingungen ohne Faktorangabe)
        n_last = max(int(self.n_schritte), 1)
        if schritt is None or int(schritt) == n_last:
            cell_part = np.asarray(s.cell_part)
            vz = float(np.prod(self.h))
            for p, mw in sorted((getattr(s, "waerme_quellen", None) or {}).items()):
                p, mw = int(p), float(mw)
                sel = np.nonzero(cell_part == p)[0]
                if mw == 0.0 or not len(sel):
                    continue
                vc = vz * self.vf[sel]                          # Volumen im Material je Zelle (Füllanteil)
                vol = float(vc.sum())
                q = mw / vol
                f += np.bincount(cells[sel].ravel(), weights=np.repeat(q * vc / 8.0, 8), minlength=n)
                nm = self._name(p)
                eintraege.append(dict(index=len(eintraege), schluessel=f"quelle_{p}",
                                      anzeige=f"Wärmequelle „{nm or 'Bauteil ' + str(p + 1)}“", art="quelle", inhalt=vol, zeilen=None,
                                      knoten=None, q=q, teil=p))
        # WB1 (N71): ganzes Bauteil auf fester Temperatur – alle Knoten seiner Zellen festgehalten (wie „Temperatur auf Fläche“,
        # Faktor wie die Wärmequelle: im letzten Lastschritt der Wert, davor die Bezugstemperatur); Reaktion = Wärme, die über
        # das Bauteil zu- (+) oder abgeführt wird
        f_halten = 1.0 if (schritt is None or int(schritt) == n_last) else 0.0
        cell_part_h = np.asarray(s.cell_part)
        for p, t_c in sorted((getattr(s, "waerme_halten", None) or {}).items()):
            p = int(p)
            sel = np.nonzero(cell_part_h == p)[0]
            if not len(sel):
                continue
            kn = np.unique(cells[sel].ravel())
            neu = kn[~fest[kn]]
            fest[neu] = True
            T_fest[neu] = self.bezug + f_halten * (float(t_c) - self.bezug)
            gehalten.add(p)
            eintraege.append(dict(index=len(eintraege), schluessel=f"halten_{p}",
                                  anzeige=halten_anzeige(self._name(p), float(t_c)), art=TEMP_BAUTEIL,
                                  inhalt=0.0, zeilen=None, knoten=neu, teil=p))
        t_flaechen = time.time()

        # Wärme zwischen Bauteilen über die Kopplungspunkte: Verbund ideal (TR1), Kontakte mit „überträgt Wärme“ und Paare
        # „nur Wärme“ mit h_c bzw. ideal (TR2)
        v_nodes, v_w, v_k, v_a, paare, fugen = self._kopplungen(lam_p, hmin)

        # bestimmt? Jede Bauteilgruppe (über Verbund verbunden) braucht Temperatur oder Konvektion
        gruppen = self._inseln(paare)
        offen = [g for g in gruppen if not g & gehalten]
        if offen:
            if len(gruppen) == 1:
                raise WaermeFehler("Mindestens eine Fläche braucht eine Temperatur oder Konvektion – sonst ist die Temperatur "
                                   "nicht bestimmt (die Wärme kann nirgends hin). Abhilfe: „Temperatur auf Fläche“ oder "
                                   "„Konvektion“ auf eine Fläche legen.")
            namen = ", ".join(f"Bauteil {p + 1}" for g in offen for p in sorted(g))
            raise WaermeFehler(f"Mindestens eine Fläche braucht eine Temperatur oder Konvektion – bei {namen} fehlt beides "
                               "(diese Bauteile tauschen mit den übrigen keine Wärme aus: kein Verbund, kein Kontakt mit "
                               "„Überträgt Wärme“, kein Paar „Nur Wärme“ mit gegenüberliegenden Flächen). Abhilfe: dort "
                               "„Temperatur auf Fläche“ oder „Konvektion“ auf eine Fläche legen oder einen Wärmeübergang "
                               "zu einem anderen Bauteil anlegen.")

        # Knoten ohne Zelle festhalten (keine Nullzeilen)
        lose = ~self.benutzt
        fest |= lose
        T_fest[lose] = self.bezug

        nodes = np.concatenate(b_nodes) if b_nodes else np.zeros((0, 8), np.int64)
        ww = np.concatenate(b_w) if b_w else np.zeros((0, 8))
        kk = np.concatenate(b_k) if b_k else np.zeros(0)
        ziel = np.concatenate(b_ziel) if b_ziel else np.zeros(0)
        f_ohne_zeilen = f.copy()
        if len(kk):
            f += np.bincount(nodes.ravel(), weights=(ww * (kk * ziel)[:, None]).ravel(), minlength=n)
        R, RV = len(kk), len(v_k)
        strahl = [e for e in eintraege if e.get("eps") is not None and e["zeilen"] is not None]
        t_wand = None
        if strahl:
            # Startschätzung der Wandtemperatur (nahe an der Lösung → wenige Runden): Wärme, die zugeführt wird (Heizleistung,
            # Wärmestromdichte, Quelle), muss über die Strahlungsflächen weg: T⁴ = Q/(σ·Σε·A) + T∞⁴ (alle anderen Senken
            # ignoriert → eher zu heiß, die Wiederholung gleicht aus); mit festen Temperaturen höchstens bis zur Mitte zwischen
            # T∞ und der heißesten festen Temperatur
            tu_ = np.concatenate([np.full(e["zeilen"][1] - e["zeilen"][0], e["t_u"]) for e in strahl])
            eps_a = sum(e["eps"] * float(np.sum(e["a"])) for e in strahl)
            t_start = float(np.mean(tu_))
            q_ein = float(f_ohne_zeilen.sum())
            if q_ein > 0.0 and eps_a > 0.0:
                t4 = q_ein / (STEFAN_BOLTZMANN * eps_a) + float(np.mean((tu_ + 273.15) ** 4))
                t_start = max(t_start, t4 ** 0.25 - 273.15)
            heiss = [float(T_fest[fest & self.benutzt].max())] if np.any(fest & self.benutzt) else []
            if len(ziel):
                heiss.append(float(np.max(ziel)))
            if heiss and max(heiss) > float(np.mean(tu_)) and not q_ein > 0.0:
                t_start = max(t_start, float(np.mean(tu_)) + 0.5 * (max(heiss) - float(np.mean(tu_))))
            t_wand = np.full(len(tu_), t_start)
            a0_ = 0
            for e in strahl:
                a_, b_ = e["zeilen"]
                kk[a_:b_] = strahl_leitwert(t_wand[a0_:a0_ + b_ - a_], e["t_u"], e["eps"]) * e["a"]
                a0_ += b_ - a_
            f = f_ohne_zeilen + np.bincount(nodes.ravel(), weights=(ww * (kk * ziel)[:, None]).ravel(), minlength=n)
        t_aufbau = time.time()

        # ---- GPU
        dev = wp.get_device()
        g_cells = wp.array(cells.astype(np.int32), dtype=wp.int32, device=dev)
        g_lam = wp.array(lam_c, dtype=wp.float64, device=dev)
        g_pat = wp.array(pat, dtype=wp.int32, device=dev)
        g_K = wp.array(K, dtype=wp.float64, device=dev)
        g_nodes = wp.array(nodes.astype(np.int32) if R else np.zeros((1, 8), np.int32), dtype=wp.int32, device=dev)
        g_w = wp.array(ww if R else np.zeros((1, 8)), dtype=wp.float64, device=dev)
        g_k = wp.array(kk if R else np.zeros(1), dtype=wp.float64, device=dev)
        g_vnodes = wp.array(v_nodes.astype(np.int32) if RV else np.zeros((1, 16), np.int32), dtype=wp.int32, device=dev)
        g_vw = wp.array(v_w if RV else np.zeros((1, 16)), dtype=wp.float64, device=dev)
        g_vk = wp.array(v_k if RV else np.zeros(1), dtype=wp.float64, device=dev)
        g_fest = wp.array(fest.astype(np.int32), dtype=wp.int32, device=dev)
        tmp = wp.zeros(n, dtype=wp.float64, device=dev)
        Ax = wp.zeros(n, dtype=wp.float64, device=dev)
        n_c = len(cells)

        def voll_anwenden(x, y):
            """y = A x (ungekürzt: Zellen + Flächen- und Verbundzeilen)."""
            y.zero_()
            wp.launch(_zellen_kernel, dim=n_c, inputs=[g_cells, g_lam, g_pat, g_K, x, y], device=dev)
            if R:
                wp.launch(_zeilen_kernel, dim=R, inputs=[g_nodes, g_w, g_k, 8, x, y], device=dev)
            if RV:
                wp.launch(_zeilen_kernel, dim=RV, inputs=[g_vnodes, g_vw, g_vk, 16, x, y], device=dev)

        def matvec(x, y, z, alpha, beta):
            """z = α·A′x + β·y mit A′ = P A P + (I − P) (P: freie Knoten)."""
            wp.launch(_maskieren_kernel, dim=n, inputs=[x, g_fest, tmp], device=dev)
            voll_anwenden(tmp, Ax)
            wp.launch(_kombinieren_kernel, dim=n, inputs=[Ax, x, g_fest, y, z, wp.float64(alpha), wp.float64(beta)],
                      device=dev)

        def diag_invers():
            d = np.bincount(cells.ravel(), weights=(lam_c[:, None] * np.einsum("pii->pi", K)[pat]).ravel(), minlength=n)
            if R:
                d += np.bincount(nodes.ravel(), weights=(kk[:, None] * ww * ww).ravel(), minlength=n)
            if RV:
                d += np.bincount(v_nodes.ravel(), weights=(v_k[:, None] * v_w * v_w).ravel(), minlength=n)
            d[fest] = 1.0
            return wp.array(1.0 / np.where(d > 0.0, d, 1.0), dtype=wp.float64, device=dev)

        g_invd = diag_invers()                                      # Diagonal-Vorkonditionierer (Jacobi)

        def vorkond(x, y, z, alpha, beta):
            wp.launch(_jacobi_kernel, dim=n, inputs=[x, g_invd, y, z, wp.float64(alpha), wp.float64(beta)], device=dev)

        from warp.optim.linear import LinearOperator, cg
        A_op = LinearOperator((n, n), wp.float64, dev, matvec)
        M_op = LinearOperator((n, n), wp.float64, dev, vorkond)

        # rechte Seite: u = u_D + v, v = 0 an festen Knoten; (P A P + I − P) v = P (f − A u_D)
        uD = np.where(fest, T_fest, 0.0)
        g_uD = wp.array(uD, dtype=wp.float64, device=dev)
        AuD = wp.zeros(n, dtype=wp.float64, device=dev)
        g_v = wp.zeros(n, dtype=wp.float64, device=dev)
        it, res, nb = 0, 0.0, 0.0
        t_gpu = time.time()

        def loese():
            """Eine lineare Lösung mit den aktuellen Leitwerten (Warmstart mit dem letzten v); → (Iterationen, Residuum, ‖b‖)."""
            voll_anwenden(g_uD, AuD)
            b_ = np.where(fest, 0.0, f - AuD.numpy())
            g_b = wp.array(b_, dtype=wp.float64, device=dev)
            nb_ = float(np.linalg.norm(b_))
            it_, res_ = 0, 0.0
            if nb_ > 0.0:
                try:
                    it_, res_, _atol = cg(A_op, g_b, g_v, tol=TOL, maxiter=MAXITER, M=M_op, check_every=PRUEF_ALLE,
                                          use_cuda_graph=True)
                except Exception as ex:                   # noqa: BLE001 – ohne CUDA-Graph (ältere Treiber) genauso
                    print(f"Wärmerechnung: CG ohne CUDA-Graph ({ex})")
                    g_v.zero_()
                    it_, res_, _atol = cg(A_op, g_b, g_v, tol=TOL, maxiter=MAXITER, M=M_op, check_every=PRUEF_ALLE,
                                          use_cuda_graph=False)
                wp.synchronize_device(dev)
            return it_, res_, nb_

        # Strahlung (TM6): Wiederholung mit linearisiertem Leitwert, bis die Wandtemperaturen sich nicht mehr ändern
        runden, strahl_diff, strahl_ok = 1, 0.0, True
        it, res, nb = loese()
        it_gesamt = it
        T = uD + g_v.numpy()
        if strahl:
            def wand(T_):
                return np.einsum("rj,rj->r", ww, T_[nodes])
            omega, r_alt = 1.0, None
            while True:
                neu_w = np.concatenate([wand(T)[e["zeilen"][0]:e["zeilen"][1]] for e in strahl])
                r_neu = neu_w - t_wand                           # Rest der Fixpunktabbildung T_Wand → T_neu
                strahl_diff = float(np.max(np.abs(r_neu)))
                if strahl_diff < STRAHL_TOL:
                    break
                if runden >= STRAHL_MAXRUNDEN:
                    strahl_ok = False
                    break
                if r_alt is not None:                            # Aitken-Dämpfung: ω aus dem Verhältnis der letzten Reste
                    dr = r_neu - r_alt
                    nn = float(dr @ dr)
                    if nn > 0.0:
                        omega = float(np.clip(-omega * float(r_alt @ dr) / nn, 0.05, 1.0))
                r_alt = r_neu
                t_wand = t_wand + omega * r_neu
                t_wand = np.maximum(t_wand, -272.0)
                a0_ = 0
                for e in strahl:
                    a_, b_ = e["zeilen"]
                    kk[a_:b_] = strahl_leitwert(t_wand[a0_:a0_ + b_ - a_], e["t_u"], e["eps"]) * e["a"]
                    a0_ += b_ - a_
                f = f_ohne_zeilen + np.bincount(nodes.ravel(), weights=(ww * (kk * ziel)[:, None]).ravel(), minlength=n)
                g_k = wp.array(kk, dtype=wp.float64, device=dev)
                g_invd = diag_invers()
                runden += 1
                it, res, nb = loese()
                it_gesamt += it
                T = uD + g_v.numpy()
        it = it_gesamt
        rel = float(res) / nb if nb > 0.0 else 0.0
        konv = bool(nb == 0.0 or rel <= 10.0 * TOL)
        t_cg = time.time()

        # Reaktion an festen Knoten: r = A u − f (Wärme, die die Temperaturfläche zuführt; + = hinein)
        g_T = wp.array(T, dtype=wp.float64, device=dev)
        voll_anwenden(g_T, AuD)
        r = AuD.numpy() - f
        # Speicher freigeben (voll_anwenden greift auf die Namen zu: auf None setzen statt del)
        g_cells = g_lam = g_pat = g_K = g_nodes = g_w = g_k = g_vnodes = g_vw = g_vk = g_fest = tmp = Ax = g_uD = AuD = g_v = g_T = None

        # ---- Bilanz je Randbedingung (mW, + = zugeführt)
        Tw = np.einsum("rj,rj->r", ww, T[nodes]) if R else np.zeros(0)
        zeilen_out = []
        for e in eintraege:
            q_mw = None
            if e["art"] == Art.KONVEKTION.value and e["zeilen"] is not None:
                a0, a1 = e["zeilen"]
                q_mw = float((kk[a0:a1] * (ziel[a0:a1] - Tw[a0:a1])).sum())
            elif e["art"] == Art.STRAHLUNG.value and e["zeilen"] is not None:
                a0, a1 = e["zeilen"]                      # TM6: −ε·σ·Σ A·(T_K⁴ − T∞_K⁴) an den Wandpunkten
                q_mw = -e["eps"] * STEFAN_BOLTZMANN * float((e["a"] * ((Tw[a0:a1] + 273.15) ** 4 - (e["t_u"] + 273.15) ** 4)).sum())
            elif e["art"] in (Art.TEMP_FLAECHE.value, TEMP_BAUTEIL) and (e["knoten"] is not None or e["zeilen"] is not None):
                q_mw = 0.0
                if e["knoten"] is not None:
                    q_mw += float(r[e["knoten"]].sum())
                if e["zeilen"] is not None:
                    a0, a1 = e["zeilen"]
                    q_mw += float((kk[a0:a1] * (ziel[a0:a1] - Tw[a0:a1])).sum())
            elif e.get("q") is not None:
                q_mw = float(e["q"]) * float(e["inhalt"])
            zeilen_out.append(dict(anzeige=e["anzeige"], art=e["art"], schluessel=e["schluessel"], flaechen=[],
                                   watt=None if q_mw is None else MW_ZU_W * q_mw, inhalt_mm2=float(e["inhalt"])))
            if e.get("teil") is not None:
                zeilen_out[-1]["teil"] = int(e["teil"])
        try:
            from src.postprocessing.waermebilanz import summe
        except ImportError:                           # pragma: no cover
            from postprocessing.waermebilanz import summe
        bil = summe(zeilen_out)
        if bil.get("keine_zufuhr") and (schritt is None or int(schritt) == max(int(self.n_schritte), 1)):
            # WG1: keine Wärme zu- oder abgeführt (im letzten Schritt) – statt „Bilanz 100 %“ ein Hinweis
            try:
                from src.postprocessing.waermebilanz import keine_zufuhr_text
            except ImportError:                       # pragma: no cover
                from postprocessing.waermebilanz import keine_zufuhr_text
            s._warn("hinweis", "Keine Wärmezufuhr", keine_zufuhr_text(bil))
        if fugen:                                     # TR2: Wärme über die Fugen (innerer Strom, nicht in der Summe)
            bil["fugen"] = self._fugen(fugen, v_nodes, v_w, v_k, v_a, T)

        # ---- Wärmestromdichte je Zelle (−λ∇T in der Mitte) → Knoten (Mittel mit Füllanteil als Gewicht)
        G0 = mitten_gradient(self.h)                                     # (3, 8)
        qc = -lam_c[:, None] * (T[cells] @ G0.T)                         # (n_c, 3) mW/mm²
        idx = cells.ravel()
        wz = self.vf
        sw = np.bincount(idx, weights=np.repeat(wz, 8), minlength=n)
        wq = wz[:, None] * qc                                            # WR1: einmal statt je Richtung
        qn = np.stack([np.bincount(idx, weights=np.repeat(wq[:, d], 8), minlength=n) for d in range(3)], axis=1)
        qn /= np.maximum(sw, 1e-30)[:, None]
        if len(np.unique(lam_c)) == 1:
            lam_n = np.full(n, float(lam_c[0]))
        else:
            lam_n = np.zeros(n)
            np.maximum.at(lam_n, idx, np.repeat(lam_c, 8))
        qb = np.linalg.norm(qn, axis=1)
        felder = {
            "nodal_temperature": T,
            "nodal_delta_t": T - self.bezug,
            "nodal_heat_flux": FLUSS_ZU_W_M2 * qb,
            "nodal_heat_flux_x": FLUSS_ZU_W_M2 * qn[:, 0],
            "nodal_heat_flux_y": FLUSS_ZU_W_M2 * qn[:, 1],
            "nodal_heat_flux_z": FLUSS_ZU_W_M2 * qn[:, 2],
            "nodal_temp_gradient": qb / np.maximum(lam_n, 1e-30),
            "waermebilanz": bil,
        }
        # kleinste/größte Temperatur im Bauteil: Knoten voller Zellen, feste Knoten und Punkte der CAD-Flächen – Knoten
        # außerhalb des Materials (Randzellen) setzen das Feld nur fort und zählen nicht
        innen = np.zeros(n, dtype=bool)
        innen[cells[pat == 0]] = True
        innen |= fest & self.benutzt
        werte = np.concatenate([T[innen], Tw])
        if not len(werte):
            werte = T[self.benutzt]
        # TM6: Werkstoffgrenze – größte Temperatur der Knoten (im Material) je Bauteil gegen T_max
        try:
            from src.postprocessing.waermebilanz import grenz_pruefung, grenz_text, quellen_hinweise
        except ImportError:                           # pragma: no cover
            from postprocessing.waermebilanz import grenz_pruefung, grenz_text, quellen_hinweise
        cell_part_ = np.asarray(s.cell_part)
        pts = np.asarray(s.voxel_mesh.points, float)
        # WR1 (TM6-Rest 6): zusätzlich die Punkte der CAD-Flächen aller Wärme-Randbedingungen (je Zelle zusammengefasst, wie
        # die Flächenzeilen; mit Standard-Luft also alle freien Außenflächen) – an einer Fläche mit Konvektion/Wärmestrom kann
        # die Oberfläche wärmer sein als der nächste Knoten im Material
        if flaechen_pkt:
            fp_nd = np.concatenate([x[0] for x in flaechen_pkt])
            fp_w = np.concatenate([x[1] for x in flaechen_pkt])
            fp_tp = np.concatenate([x[2] for x in flaechen_pkt])
            fp_T = np.einsum("rj,rj->r", fp_w, T[fp_nd])
            fp_xyz = np.einsum("rj,rjk->rk", fp_w, pts[fp_nd])
        else:
            fp_tp, fp_T, fp_xyz = np.zeros(0, np.int64), np.zeros(0), np.zeros((0, 3))
        teile_, t_kn, t_fl, quell_teile = [], {}, {}, []
        quellen_ = {int(k): float(v) for k, v in (getattr(s, "waerme_quellen", None) or {}).items()}
        for p, m in enumerate(s.part_mats):
            if p not in self.teile:
                continue
            im = np.zeros(n, dtype=bool)                  # WR1: Knotenmaske statt np.unique (gleiche, sortierte Knoten)
            im[cells[cell_part_ == p]] = True
            kn = np.flatnonzero(im & innen)
            sel_f = fp_tp == p
            if len(kn):
                t_kn[p] = float(np.max(T[kn]))
                if quellen_.get(p):                       # WG1: Spanne im Bauteil mit Wärmequelle (Hinweis schlechter Leiter)
                    quell_teile.append((self._name(p) or f"Bauteil {p + 1}", m.get("lam"), MW_ZU_W * quellen_[p],
                                        float(np.min(T[kn])), float(np.max(T[kn]))))
            if np.any(sel_f):
                t_fl[p] = float(np.max(fp_T[sel_f]))
            if m.get("t_max") is None:
                continue
            teile_.append((self._name(p), m["t_max"], m.get("name") or "", kn, (fp_T[sel_f], fp_xyz[sel_f])))
        self.info.update(t_max_knoten_teil=t_kn, t_max_flaeche_teil=t_fl)
        grenzen = grenz_pruefung(teile_, T, pts)
        if grenzen:
            bil["grenzen"] = grenzen
            for g in grenzen:
                g["rahmen"] = True                     # Ort im Rahmen des Gitters (Anzeige: · R ins Modellsystem)
                s._warn("warnung", f"Werkstoffgrenze überschritten ({g['bauteil']})",
                        grenz_text(g, mit_ort=False))
        if schritt is None or int(schritt) == max(int(self.n_schritte), 1):
            for txt in quellen_hinweise(quell_teile):     # WG1
                s._warn("hinweis", "Wärmequelle in schlecht leitendem Bauteil", txt)
                bil.setdefault("hinweise", []).append(txt)
        self.info.update(t_min=float(np.min(werte)), t_max=float(np.max(werte)))
        t_ende = time.time()
        self.info.update(iterationen=int(it), residuum=rel, konvergiert=konv, knoten=int(n), zellen=int(n_c),
                         randmuster=int(len(K) - 1), zeilen=int(R), verbundzeilen=int(RV),
                         feste_knoten=int(fest.sum() - lose.sum()),
                         zeit_s=t_ende - t0, zeit_cg_s=t_cg - t_gpu, zeit_aufbau_s=t_aufbau - t0,
                         zeit_zellen_s=t_zellen - t0, zeit_flaechen_s=t_flaechen - t_zellen, zeit_nach_s=t_ende - t_cg)
        self.info.update(strahl_runden=int(runden) if strahl else 0, strahl_diff=float(strahl_diff), strahl_konvergiert=bool(strahl_ok))
        felder["waerme_info"] = dict(self.info)
        print(f"Wärmerechnung (Rapid): {n} Knoten, {n_c} Zellen ({len(K) - 1} Randmuster), {R} Flächen-/{RV} Kopplungszeilen "
              f"({self.info.get('verbund_punkte', 0)} Verbund, {self.info.get('kontakt_punkte', 0)} Kontakt/nur Wärme), "
              f"{int(fest.sum() - lose.sum())} feste Knoten; CG {it} Iterationen, Residuum {rel:.2e} in "
              f"{t_cg - t_gpu:.2f} s; gesamt {t_ende - t0:.2f} s (Zellen {t_zellen - t0:.2f}, Flächen {t_flaechen - t_zellen:.2f}, "
              f"Rest {t_aufbau - t_flaechen:.2f}, GPU-Vorbereitung {t_gpu - t_aufbau:.2f}, danach {t_ende - t_cg:.2f}); "
              f"T {self.info['t_min']:.4g} … {self.info['t_max']:.4g} °C, Bilanz {bil['abweichung_prozent']:.3g} %")
        if strahl and not strahl_ok:
            s._warn("warnung", "Strahlung nicht konvergiert",
                    f"Die Strahlungsrechnung wurde nach {STRAHL_MAXRUNDEN} Wiederholungen abgebrochen (Wandtemperatur ändert sich noch "
                    f"um {strahl_diff:.2g} K, Ziel {STRAHL_TOL:g} K). Das Temperaturfeld ist ungenau. Abhilfe: kleineren "
                    "Emissionsgrad oder mehr Kühlung (Konvektion) prüfen, Wärmeleistung kontrollieren.")
        if not konv:
            s._warn("warnung", "Wärmerechnung nicht konvergiert",
                    f"Die Temperaturrechnung erreichte die Genauigkeit nicht (Residuum {rel:.1e} nach {it} Iterationen). "
                    "Das Temperaturfeld ist ungenau.")
        return felder
