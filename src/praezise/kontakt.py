"""Kontakt der Exact-Rechnung (PR6, Doku 51 § 10): Flächenpaare im Netz, Haupt-/Nebenseite, Steifigkeit,
Anfangsspalt und -durchdringung, Kontaktkräfte aus der .dat, Haften/Gleiten/offen je Knoten.

Kontaktarten des Programms (Doku 25 § 2) → CalculiX, Fläche zu Fläche (`*CONTACT PAIR, TYPE=SURFACE TO SURFACE`):

| Art | CalculiX |
|---|---|
| Verbund | gemeinsames Netz (Vernetzer, `occ.fragment`), keine Karte |
| reibungsfrei | `PRESSURE-OVERCLOSURE=LINEAR`, Steifigkeit K – Abheben, großes Gleiten |
| Reibung μ | wie reibungsfrei + `*FRICTION` μ, Haftsteifigkeit λ = K/10 (Empfehlung CalculiX) |
| ohne Abheben | `PRESSURE-OVERCLOSURE=TIED` (auch Zug), CalculiX verlangt eine Haftsteifigkeit: λ = K·10⁻⁵ (Gleiten nahezu frei) |

Steifigkeit **automatisch**: K = α·E_min/h_Neben (MPa/mm), α = 10 – die Durchdringung ist dann p·h/(10·E), am
Hertz-Fall 0,0006 mm bei 0,2 mm Netz (PR0: 50·E/mm bei h = 0,2 mm, p₀ +1,31 %); mit Gummi α = 100 (PK5). Der Anwender
stellt nichts ein.

Nebenseite (slave) = feineres Netz in der Kontaktzone; bei gleicher Netzweite (±5 %) die kleinere Kontaktfläche, danach
die stärker gekrümmte (wie der Rapid-Modus, Doku 25 § 3). Kontaktflächen sind ganze Programmflächen, auf denen
mindestens ein Dreieck einem Dreieck der Gegenseite im Suchabstand zugewandt gegenüberliegt (Normalen n₁·n₂ < −0,3).

Kein Qt, kein Gmsh: läuft im Programm und im Vernetzer.
"""
import math
import re
from dataclasses import dataclass, field

import numpy as np

ALPHA_K = 10.0          # K = α·E_min/h_Neben
# EX1/E6: plastischer Werkstoff im Kontakt – weicher Kontakt (α = 0,1). Eine fließende Kante unter einem steifen Gegenstück
# verzerrte mit α = 10 die Elemente (Schnapphaken-Referenz: Abbruch bei 28 % des Wegs, α = 1 bei 32 %); mit α = 0,1 gleichmäßig
# 6–8 Iterationen je Inkrement (Doku 33 „EX1“). Eindringen bei Druck p: p·h/(0,1·E).
ALPHA_K_PLASTIK = 0.1
ALPHA_K_GUMMI = 100.0   # PK5: Gummi – Druck/E ist dort 0,3 … 0,5 statt 10⁻³ (Metall), mit α = 10 dringt die Nebenseite
                        # 0,04·h ein (O-Ring P20: 1,5 … 3 % der Verpressung, Kraft hängt vom Netz ab, Doku 33 „PK5“)
HAFT_TEILER = 10.0      # Haftsteifigkeit λ = K/10
# EX1/E7: ohne Abheben = reibungsfrei wie in Rapid. CalculiX braucht bei TIED eine Haftsteifigkeit; mit λ = K·10⁻⁵
# übertrug der Gleitversuch Block auf Block bei 0,1 mm Weg 44 N Schub, mit K·10⁻⁹ 0,004 N (gleiche Größenordnung wie die
# Stabilisierung 1e-9 in Rapid); ein nur über den Kontakt gehaltener Block rechnet weiter stabil (Doku 33 „EX1“).
TIED_SCHUB = 1e-9       # ohne Abheben: λ = K·10⁻⁹
NORMALEN_COS = -0.3     # Normalen zugewandt (wie contact.detect_contact_pairs im Rapid-Modus)
GLEICH = 0.05           # Netzweiten innerhalb ±5 % gelten als gleich
EBEN_GRAD = 2.0         # Kontaktseite gilt als eben, wenn ihre Normalen höchstens 2° von der mittleren abweichen
SUCH_STANDARD = 0.005   # Suchabstand ohne Angabe: 0,5 % der Diagonale (wie contact.default_search_distance), ≥ 0,05 mm
STATUS = {0: "offen", 1: "haftet", 2: "gleitet", 3: "geschlossen"}   # 3 = geschlossen ohne Reibung
WEICH_ANTEIL = 0.05     # PK5: weiches Teil = Gummi oder E ≤ 5 % des Gegenstücks (Kunststoff gegen Stahl)
UEBERMASS_GRENZE = 0.01 # PK5: Übermaß eines weichen Teils ab 0,01·h_Neben schrittweise herausdrücken


def neben_regel(auftrag, k):
    """EX1/E6: Nebenseite „a“/„b“ eines Kontaktpaars aus Vorgabe oder Starrheit – None = nach dem Netz.
    Gemeinsame Regel für kontakt.paare (Rechnung) und netzsteuerung.kontakt_groessen (feines Netz auf der Nebenseite):
    vorher wählte die Netzsteuerung die kleinere Fläche, die Rechnung das verformbare Teil – beim starren Block fein vernetzt,
    der grobe Haken aber Nebenseite: die Blockkante drang zwischen den Hakenknoten ein (P18-Referenz plastisch)."""
    if k.neben in ("a", "b"):
        return k.neben
    wa, wb = (auftrag.bauteile[t].werkstoff for t in (k.bauteil_a, k.bauteil_b))
    sa, sb = bool(getattr(wa, "starr", False)), bool(getattr(wb, "starr", False))
    if sa != sb:                                       # UA6: Nebenseite = verformbares Bauteil
        return "b" if sa else "a"
    return None


def such_abstand(k, diagonale):
    """Suchabstand eines Kontaktpaars (mm): Angabe des Projekts, sonst 0,5 % der Diagonale, mindestens 0,05 mm; nie
    kleiner als „Berührung bis“."""
    s = float(k.suchabstand or 0.0)
    if s <= 0.0:
        s = max(SUCH_STANDARD * float(diagonale), 0.05)
    return max(s, float(k.spalt_schliessen or 0.0))


def flaechen_vorschlag(form_a, form_b, such):
    """UA6 (U26): vorgeschlagene Kontaktflächen zweier Bauteile (OCP-Formen, TopoDS) vor dem Vernetzen – Flächen beider
    Seiten, die näher als `such` liegen (Hüllquader, dann BRepExtrema wie vernetzer.kontakt_kandidaten) UND sich an den
    nächsten Punkten zugewandt sind (Normalen ≤ NORMALEN_COS wie kontakt.paare). Seitenflächen, die die Gegenseite nur
    an einer Kante berühren (Stirnfläche des Zylinders am Linienkontakt), gehören nicht dazu.
    Rückgabe: (Indizes in ordered_faces(form_a), Indizes in ordered_faces(form_b), Flächen A, Flächen B)."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepBndLib import BRepBndLib
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.Bnd import Bnd_Box
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    from OCP.gp import gp_Pnt, gp_Vec
    from src.geometry.geometry_edit import ordered_faces

    def flaechen(form):
        out = []
        for f in ordered_faces(form):
            b = Bnd_Box()
            BRepBndLib.Add_s(f, b)
            lo, hi = b.CornerMin(), b.CornerMax()
            out.append((f, np.array([lo.X(), lo.Y(), lo.Z(), hi.X(), hi.Y(), hi.Z()])))
        return out

    def normale(f, p):
        uv = ShapeAnalysis_Surface(BRep_Tool.Surface_s(f)).ValueOfUV(p, 1e-7)
        q, n = gp_Pnt(), gp_Vec()
        BRepGProp_Face(f).Normal(uv.X(), uv.Y(), q, n)
        v = np.array([n.X(), n.Y(), n.Z()])
        return v / max(float(np.linalg.norm(v)), 1e-30)

    FA, FB = flaechen(form_a), flaechen(form_b)
    sa, sb = set(), set()
    for i, (f, bf) in enumerate(FA):
        for j, (g, bg) in enumerate(FB):
            if np.any(bf[:3] > bg[3:] + such) or np.any(bg[:3] > bf[3:] + such):
                continue
            d = BRepExtrema_DistShapeShape(f, g)
            if not d.IsDone() or d.Value() > such:
                continue
            for s in range(1, d.NbSolution() + 1):
                try:
                    if float(normale(f, d.PointOnShape1(s)) @ normale(g, d.PointOnShape2(s))) <= NORMALEN_COS:
                        sa.add(i)
                        sb.add(j)
                        break
                except Exception:                    # Punkt auf einer entarteten Stelle (Pol) – nächste Lösung
                    continue
    return sorted(sa), sorted(sb), [FA[i][0] for i in sorted(sa)], [FB[j][0] for j in sorted(sb)]


def e_modul(w):
    """E-Modul (Anfangswert) eines Werkstoffs für die Kontaktsteifigkeit; Gummi: E₀ = 3·μ₀ (inkompressibel)."""
    if w.verhalten == "hyperelastisch":
        p = {k: float(v) for k, v in (w.hyper_parameter or {}).items() if v not in (None, "")}
        mu0 = (sum(v for k, v in p.items() if k.startswith("MU")) if w.hyper_modell == "ogden"
               else 2.0 * (p.get("C10", 0.0) + p.get("C01", 0.0)))
        return max(3.0 * mu0, 1e-6)
    return float(w.E)


# ---------------------------------------------------------------------------------------------- Dreiecke
def verbund_tie_karten(netz, auftrag, praefix="V", fest_teile=()):
    """KT2: Verbund nur auf gewählten Flächen (auftrag.verbund_gewaehlt) – die Bauteile sind getrennt vernetzt
    (vernetzer.verbund_fragmentieren lässt sie aus), *TIE verbindet nur die gewählten Flächen (Nebenseite = kleinere
    Fläche, Lagetoleranz = Suchabstand). Gilt für Verschiebung und Temperatur (Mechanik und Wärmerechnung). Wie Rapid:
    ungewählte berührende Flächen sind nicht verbunden. Rückgabe: Liste der Karten (leer ohne solche Paare).
    WB1: `fest_teile` = Bauteile, deren Knoten alle festgehalten sind (Wärme: „Bauteil auf Temperatur halten“) – sie werden
    nie Nebenseite (abhängige Knoten der Kopplung): sonst fehlt der Wärmestrom über die Fuge in ihrer Reaktion (RFL)."""
    fest_teile = set(fest_teile or ())
    from src.praezise.auftrag import verbund_gewaehlt
    z = []
    paare = [(i, k) for i, k in enumerate(auftrag.kontakte) if verbund_gewaehlt(k)]
    if not paare:
        return z
    diag = float(np.linalg.norm(np.ptp(np.asarray(netz.knoten, float), axis=0)))
    for i, k in paare:
        fa, fb = [int(n) for n in k.kontaktflaechen_a], [int(n) for n in k.kontaktflaechen_b]
        neben, haupt = (fa, fb) if float(dreiecke(netz, fa)[2].sum()) <= float(dreiecke(netz, fb)[2].sum()) else (fb, fa)
        teil_neben = k.bauteil_a if neben is fa else k.bauteil_b
        teil_haupt = k.bauteil_b if neben is fa else k.bauteil_a
        if teil_neben in fest_teile and teil_haupt not in fest_teile:      # WB1: gehaltenes Bauteil führt
            neben, haupt = haupt, neben
        for name, fl in ((f"{praefix}N{i}", neben), (f"{praefix}H{i}", haupt)):
            el, sd = netz.elementseiten(fl)
            z.append(f"*SURFACE, NAME={name}, TYPE=ELEMENT\n" + "\n".join(f"{e + 1}, S{s}" for e, s in zip(el, sd)))
        # ADJUST=NO: Knoten der Nebenseite nicht auf die Hauptseite verschieben – bei Versatz bis zum Suchabstand (Prüfbaugruppe
        # 2 mm) verdrehte das Verschieben Elemente („nonpositive jacobian“); die Kopplung gilt an der Stelle, wo sie liegen
        z.append(f"*TIE, NAME={praefix}T{i}, POSITION TOLERANCE={float(such_abstand(k, diag)):.10g}, ADJUST=NO\n"
                 f"{praefix}N{i}, {praefix}H{i}")
    return z


def dreiecke(netz, nummern):
    """Dreiecke der Flächen: Schwerpunkt (k,3), Einheits-Außennormale (k,3), Inhalt (k,), größte Kante (k,), Fläche (k,),
    Eckknoten (k,3)."""
    xs, ns, a, lmax, fl, ecken = [], [], [], [], [], []
    for nr in nummern:
        tri = netz.flaechen_tri.get(nr)
        if tri is None or not len(tri):
            continue
        p = netz.knoten[tri[:, :3]]
        nv = netz.dreiecke_normalen([nr])
        inh = 0.5 * np.linalg.norm(nv, axis=1)
        xs.append(p.mean(axis=1))
        ns.append(nv / np.maximum(2.0 * inh, 1e-300)[:, None])
        a.append(inh)
        lmax.append(np.max([np.linalg.norm(p[:, i] - p[:, (i + 1) % 3], axis=1) for i in range(3)], axis=0))
        fl.append(np.full(len(tri), nr, np.int64))
        ecken.append(tri[:, :3])
    if not xs:
        z = np.zeros((0, 3))
        return z, z, np.zeros(0), np.zeros(0), np.zeros(0, np.int64), np.zeros((0, 3), np.int64)
    return (np.vstack(xs), np.vstack(ns), np.concatenate(a), np.concatenate(lmax), np.concatenate(fl),
            np.vstack(ecken))


def _gegenueber(x, n, xo, no, lo, such):
    """Je Dreieck (x, n) der eigenen Seite: liegt ein Dreieck der Gegenseite (xo, no, Kante lo) zugewandt im Suchabstand
    gegenüber? Rückgabe (bool je Dreieck, Spalt je Dreieck: (x − xo)·no, positiv = außerhalb der Gegenseite, NaN ohne
    Gegenüber)."""
    from scipy.spatial import cKDTree
    if not len(x) or not len(xo):
        return np.zeros(len(x), bool), np.full(len(x), np.nan)
    k = min(12, len(xo))
    baum = cKDTree(xo)
    _, j = baum.query(x, k=k)
    j = j.reshape(len(x), k)
    d = x[:, None, :] - xo[j]                                       # (m, k, 3)
    g = np.einsum("mkc,mkc->mk", d, no[j])                         # Normalabstand mit Vorzeichen
    t = np.linalg.norm(d - g[..., None] * no[j], axis=2)            # Abstand in der Ebene
    zu = np.einsum("mc,mkc->mk", n, no[j]) < NORMALEN_COS
    ok = zu & (np.abs(g) <= such) & (t <= 0.75 * lo[j])
    gap = np.where(ok, g, np.inf)
    beste = np.argmin(np.abs(np.where(ok, g, np.inf)), axis=1)
    sp = gap[np.arange(len(x)), beste]
    return ok.any(axis=1), np.where(np.isfinite(sp), sp, np.nan)


def _relevant(T, O, such):
    """Je Dreieck von T (dreiecke()): liegt ein Dreieck von O zugewandt (n₁·n₂ < −0,3) näher als Suchabstand +
    0,75·(Kante + Kante der Gegenseite)? Das sind die Dreiecke der Kontaktfläche (auch, was erst beim Gleiten aufeinander
    trifft, solange es im Suchabstand liegt)."""
    from scipy.spatial import cKDTree
    out = np.zeros(len(T[0]), bool)
    if not len(T[0]) or not len(O[0]):
        return out
    # je Normalenrichtung (auf 0,1 gerundet) der nächste zugewandte Teil der Gegenseite – nicht die k nächsten Dreiecke
    # überhaupt: am Schnapphaken waren das die der senkrechten Stirnfläche, die Rastfläche fehlte (Doku 33 „PR6“)
    kl, inv = np.unique(np.round(T[1], 1), axis=0, return_inverse=True)
    for c, n_ in enumerate(kl):
        m_o = O[1] @ (n_ / max(np.linalg.norm(n_), 1e-30)) < NORMALEN_COS
        if not m_o.any():
            continue
        sel = np.nonzero(np.ravel(inv) == c)[0]
        d, j = cKDTree(O[0][m_o]).query(T[0][sel])
        # Lage: liegt die Gegenseite hinter der eigenen Fläche (d_n < 0), muss sie seitlich mehr als doppelt so weit weg sein
        # (Hinterschnitt, Schnapphaken: 0,8 hinter, 2 mm seitlich); sonst blicken die Flächen durch einen Körper
        # aufeinander (Seitenflächen y = 0 / y = 4 von Haken und Gegenstück) und wären eine falsche Durchdringung
        dv = O[0][m_o][j] - T[0][sel]
        d_n = np.einsum("ij,ij->i", dv, T[1][sel])
        d_l = np.linalg.norm(dv - d_n[:, None] * T[1][sel], axis=1)
        lage = (d_n >= -0.25 * such - 0.5 * T[3][sel]) | (d_l > -2.0 * d_n)
        out[sel] = (d <= such + 0.75 * (T[3][sel] + O[3][m_o][j])) & lage
    return out


@dataclass
class Paar:
    """Kontaktpaar im Netz (Index wie Auftrag.kontakte)."""
    index: int
    art: str
    mu: float
    neben_teil: int
    haupt_teil: int
    flaechen_neben: list
    flaechen_haupt: list
    aktiv_neben: np.ndarray                  # Dreiecke der Nebenseite mit Gegenüber (bool je Dreieck der Flächen)
    h_neben: float
    h_haupt: float
    wahl_neben: np.ndarray = None            # Dreiecke der Kontaktfläche (Suchabstand + 1,5·h), Reihenfolge elementseiten
    # EX1/E6: Rollentausch (PK1) nur, wenn die Nebenseite nach dem Netz gewählt ist – liegt sie durch Vorgabe oder starres
    # Gegenstück fest (neben_regel), würde der Tausch das steife Teil zur Nebenseite machen (P18-Referenz
    # plastisch, starrer Block: Abbruch direkt nach dem Tausch bei 6,8 % des Wegs)
    tausch_erlaubt: bool = True
    wahl_haupt: np.ndarray = None
    K: float = 0.0
    lam: float = 0.0
    spalt_min: float = math.nan              # kleinster Anfangsspalt der Nebenseite (negativ = Durchdringung)
    spalt_max: float = math.nan
    flaeche_aktiv: float = 0.0               # mm², Nebenseite mit Gegenüber
    normale: np.ndarray = field(default_factory=lambda: np.zeros(3))   # Druckrichtung auf die Nebenseite (0 = gekrümmt)
    such: float = 0.0
    hinweise: list = field(default_factory=list)
    spalt_ort: np.ndarray = None             # Ort des kleinsten Anfangsspalts (Schwerpunkt des Dreiecks der Nebenseite)
    uebermass_weich: dict = None             # PK5: Übermaß an einem weichen Teil (uebermass_weich), sonst None


TIEFE_RAND = 0.1        # PK5: Übermaß bis 10 % der Modelldiagonale wird gesucht (tiefer: Punkte gelten als außen)


def _gegenseite(netz, auftrag, teil):
    """Alle Flächen eines Bauteils im Netz: (Programmflächen, Tri6 (k,6), Umlaufsinn ±1 je Tri6 → Außennormale)."""
    fl = [f.nummer for f in auftrag.flaechen if f.bauteil == teil and len(netz.flaechen_tri.get(f.nummer, ()))]
    if not fl:
        return fl, np.zeros((0, 6), np.int64), np.zeros(0)
    tri = netz.tri6(fl)
    Xk = netz.knoten[tri[:, :3]]
    aussen = np.sign(np.einsum("ij,ij->i", np.cross(Xk[:, 1] - Xk[:, 0], Xk[:, 2] - Xk[:, 0]),
                               netz.dreiecke_normalen(fl)))
    return fl, tri, aussen


def _tiefe(netz, auftrag, fl_eigen, teil_gegen, rand):
    """PK5: größte Anfangsdurchdringung (mm, ≥ 0) der Knoten auf den Flächen fl_eigen im Bauteil teil_gegen – wahrer
    Abstand zur ganzen Oberfläche des Gegenkörpers, negativ innen (Knoten der Tri6 liegen auf der wahren Fläche)."""
    fl_eigen = [n for n in fl_eigen if len(netz.flaechen_tri.get(n, ()))]
    _, tri, aussen = _gegenseite(netz, auftrag, teil_gegen)
    if not fl_eigen or not len(tri):
        return 0.0
    kn = np.unique(netz.tri6(fl_eigen))
    g = wahrer_abstand(netz.knoten[kn], netz.knoten, tri, aussen, rand=rand)
    g = g[np.isfinite(g)]
    return float(max(0.0, -g.min())) if len(g) else 0.0


def paare(netz, auftrag, diagonale=None):
    """Kontaktpaare (ohne Verbund) im Netz bestimmen. Kandidatenflächen: die vom Anwender gewählten `kontaktflaechen_a/b`
    (UK2, U26), sonst `flaechen_a/b` des Auftrags (Vernetzer, Abstand OCP), ohne Angabe alle Flächen der beiden Bauteile.
    Rückgabe: Liste `Paar`; KontaktFehler, wenn sich zwei Bauteile nirgends gegenüberliegen."""
    from src.praezise.auftrag import AuftragFehler
    if diagonale is None:
        diagonale = float(np.linalg.norm(np.ptp(netz.knoten, axis=0)))
    out = []
    namen = [b.name for b in auftrag.bauteile]
    for i, k in enumerate(auftrag.kontakte):
        if k.art == "bonded":
            continue
        such = such_abstand(k, diagonale)
        fa = (list(getattr(k, "kontaktflaechen_a", None) or ()) or list(k.flaechen_a)
              or [f.nummer for f in auftrag.flaechen if f.bauteil == k.bauteil_a])
        fb = (list(getattr(k, "kontaktflaechen_b", None) or ()) or list(k.flaechen_b)
              or [f.nummer for f in auftrag.flaechen if f.bauteil == k.bauteil_b])
        A, B = dreiecke(netz, fa), dreiecke(netz, fb)
        okA, gA = _gegenueber(A[0], A[1], B[0], B[1], B[3], such)
        okB, gB = _gegenueber(B[0], B[1], A[0], A[1], A[3], such)
        name = f"Kontakt „{namen[k.bauteil_a]}“ ↔ „{namen[k.bauteil_b]}“"
        # Kontaktflächen (großes Gleiten): jede Kandidatenfläche, deren Normalen einer Fläche der Gegenseite zugewandt sind
        # – auch wenn sie erst beim Gleiten aufeinandertreffen (Schnapphaken: Rastfläche); gegenüberliegende Dreiecke im
        # Suchabstand bestimmen Netzweite, Nebenseite und Anfangsspalt
        if k.bauteil_a == k.bauteil_b:
            raise AuftragFehler(f"{name}: Kontakt eines Bauteils mit sich selbst wird nicht unterstützt – Kontaktflächen "
                                "müssen zwei Bauteilen gehören, die sich gegenüberliegen.\nAbhilfe: Kontakt löschen oder das "
                                "Bauteil in der Geometrie teilen.")
        # PK5: Übermaß tiefer als der Suchabstand (O-Ring 0,3 mm bei Standard 0,05 mm) – sonst „kein Gegenüber“: wahre
        # Tiefe der Knoten jeder Seite im Gegenkörper (innen/außen über die Außennormale), Suchabstand des Paars ≥ 1,25·Tiefe
        tiefe = max(_tiefe(netz, auftrag, fa, k.bauteil_b, max(such, TIEFE_RAND * diagonale)),
                    _tiefe(netz, auftrag, fb, k.bauteil_a, max(such, TIEFE_RAND * diagonale)))
        if tiefe > such:
            such = 1.25 * tiefe
            okA, gA = _gegenueber(A[0], A[1], B[0], B[1], B[3], such)
            okB, gB = _gegenueber(B[0], B[1], A[0], A[1], A[3], such)
        rA, rB = _relevant(A, B, such), _relevant(B, A, such)
        zA, zB = sorted({int(f) for f in A[4][rA]}), sorted({int(f) for f in B[4][rB]})
        if not zA or not zB:
            gewaehlt = bool(getattr(k, "kontaktflaechen_a", None) or getattr(k, "kontaktflaechen_b", None))
            raise AuftragFehler(f"{name} ({k.art}): keine Flächen der beiden Bauteile sind einander zugewandt (Abstand ≤ "
                                f"{such:.3g} mm, die Flächen liegen sich nirgends gegenüber).\nAbhilfe: "
                                + ("die gewählten Kontaktflächen prüfen (liegen sie sich gegenüber?), " if gewaehlt else "")
                                + "Suchabstand des Kontakts vergrößern (Spalt größer?) oder den Kontakt löschen.")
        offen = not okA.any() or not okB.any()
        if offen:                                    # zu Beginn nichts gegenüber: Netzweite der zugewandten Flächen
            okA, okB = np.isin(A[4], zA), np.isin(B[4], zB)
        hA = float(np.median(A[3][okA]))
        hB = float(np.median(B[3][okB]))
        aA, aB = float(A[2][okA].sum()), float(B[2][okB].sum())
        starr_a, starr_b = (bool(getattr(auftrag.bauteile[t].werkstoff, "starr", False)) for t in (k.bauteil_a, k.bauteil_b))
        regel = neben_regel(auftrag, k)
        if regel is not None:                        # Vorgabe oder starr (UA6); EX1: gleiche Regel im Netz
            neben_a = regel == "a"
        elif abs(hA - hB) > GLEICH * max(hA, hB):
            neben_a = hA < hB
        elif abs(aA - aB) > GLEICH * max(aA, aB):
            neben_a = aA < aB
        else:                                        # gleich fein, gleich groß: die stärker gekrümmte Seite
            def streu(T, ok):
                n = T[1][ok]
                m = n.mean(axis=0)
                m /= max(np.linalg.norm(m), 1e-30)
                return float(np.percentile(np.degrees(np.arccos(np.clip(n @ m, -1, 1))), 95))
            neben_a = streu(A, okA) >= streu(B, okB)
        S, H, okS, gS, fS, fH, hS, hH = ((A, B, okA, gA, fa, fb, hA, hB) if neben_a else (B, A, okB, gB, fb, fa, hB, hA))
        ts = (k.bauteil_a, k.bauteil_b) if neben_a else (k.bauteil_b, k.bauteil_a)
        # Kontaktfläche im Netz = zugewandte Dreiecke im Suchabstand (_relevant), nicht ganze Flächen: weit entfernte Teile
        # wie Plattenenden und Bohrungen ließen beim Überlappstoß die Zahl der Kontaktelemente von Iteration zu Iteration
        # springen (1 916 ↔ 7 889), und die Rechnung konvergierte nicht (Doku 33 „PR6“)
        naheS, naheH = (rA, rB) if neben_a else (rB, rA)
        naheS, naheH = naheS | okS, naheH | (okA if not neben_a else okB)
        flN = sorted({int(f) for f in S[4][naheS]})
        flH = sorted({int(f) for f in H[4][naheH]})
        E = min(e_modul(auftrag.bauteile[t].werkstoff) for t in ts                 # starres Gegenstück: E der Nebenseite
                if not (getattr(auftrag.bauteile[t].werkstoff, "starr", False) and starr_a != starr_b))
        gummi = any(auftrag.bauteile[t].werkstoff.verhalten == "hyperelastisch" for t in ts)
        plastisch = any(auftrag.bauteile[t].werkstoff.verhalten == "elastisch_plastisch" for t in ts)
        K = (ALPHA_K_GUMMI if gummi else ALPHA_K_PLASTIK if plastisch else ALPHA_K) * E / hS
        lam = K * TIED_SCHUB if k.art == "no_separation" else K / HAFT_TEILER
        aktiv = np.concatenate([okS[S[4] == nr] for nr in flN])       # Reihenfolge wie Netz.elementseiten(flN)
        wahl_n = np.concatenate([naheS[S[4] == nr] for nr in flN])
        wahl_h = np.concatenate([naheH[H[4] == nr] for nr in flH])
        okH = okB if neben_a else okA

        def mittel(T, ok):                                            # mittlere Normale, Streuung (°)
            m = (T[1][ok] * T[2][ok, None]).sum(axis=0)
            m /= max(np.linalg.norm(m), 1e-30)
            return m, float(np.degrees(np.arccos(np.clip(T[1][ok] @ m, -1.0, 1.0))).max())
        nS, sS = mittel(S, okS)
        nH, sH = mittel(H, okH)
        # Druckrichtung auf die Nebenseite: Außennormale der ebeneren Seite (Hauptseite +n, Nebenseite −n); sind beide
        # gekrümmt (z. B. Presssitz), bleibt sie leer und es gelten die Summen von CalculiX (∫p dA, Schub)
        nrm = (nH if sH <= sS else -nS) if min(sS, sH) <= EBEN_GRAD else np.zeros(3)
        s_min = math.nan if offen else float(np.nanmin(gS[okS]))
        # EX2: der Spalt der Ecken-Ebenen (Schwerpunkt der Eckdreiecke) liegt an gekrümmten Flächen um die Sehne daneben –
        # Welle/Buchse 0,05 mm Spiel: −0,207 mm, Spindel 0,1 mm: −0,485 mm „Anfangsdurchdringung“, an den Knoten (wahre
        # Fläche des Gegenkörpers, _tiefe) +0,05 bzw. −0,003 mm. Durchdringung höchstens so tief wie an den Knoten.
        if np.isfinite(s_min) and s_min < 0.0:
            s_min = max(s_min, -tiefe)
        p = Paar(index=i, art=k.art, mu=float(k.mu or 0.0), neben_teil=ts[0], haupt_teil=ts[1], flaechen_neben=flN,
                 flaechen_haupt=flH, aktiv_neben=aktiv, wahl_neben=wahl_n, wahl_haupt=wahl_h, h_neben=hS, h_haupt=hH,
                 K=K, lam=lam, tausch_erlaubt=regel is None,
                 spalt_min=s_min,
                 spalt_max=math.nan if offen else float(np.nanmax(gS[okS])),
                 flaeche_aktiv=0.0 if offen else float(S[2][okS].sum()), normale=nrm, such=such)
        if not offen:
            p.spalt_ort = S[0][okS][int(np.nanargmin(gS[okS]))].copy()
        p.uebermass_weich = uebermass_weich(p, auftrag, float(k.spalt_schliessen or 0.0))
        p.hinweise = spalt_hinweise(p, name, float(k.spalt_schliessen or 0.0))
        if plastisch and not gummi:
            # OP2: weicher Kontakt bei Plastizität (EX1/E6) gibt nach wie eine Feder K·Fläche – bei vorgegebenem Weg kleinere
            # Kräfte (zwei Würfel 10 mm Stahl, Weg 0,01 mm: 7 875 statt 10 500 N, −25 %, Handrechnung Doku 33 „OP2“)
            p.hinweise.append(f"{name}: plastischer Werkstoff – der Kontakt ist weich gestellt (bei 100 MPa Kontaktdruck gibt er "
                              f"etwa {100.0 * hS / (ALPHA_K_PLASTIK * E):.3g} mm nach), damit die Rechnung an fließenden Kanten "
                              "durchläuft. Bei vorgegebener Verschiebung "
                              "werden Kräfte dadurch kleiner (Beispiel zwei Stahlwürfel: −25 %); Kraftvorgaben sind nicht "
                              "betroffen.")
        if offen:
            p.hinweise.append(f"{name}: zu Beginn kein Gegenüber im Suchabstand {such:.3g} mm – der Kontakt schließt erst "
                              "beim Verschieben (großes Gleiten); hält nichts anderes die Bauteile, bewegen sie sich bis "
                              "dahin frei.")
        out.append(p)
    return out


def _ort(x):
    return f"({x[0]:.4g}; {x[1]:.4g}; {x[2]:.4g}) mm"


def ist_weich(werkstoff, gegen):
    """PK5: weiches Teil im Kontakt – Gummi (hyperelastisch) oder E höchstens WEICH_ANTEIL des Gegenstücks."""
    return werkstoff.verhalten == "hyperelastisch" or e_modul(werkstoff) <= WEICH_ANTEIL * e_modul(gegen)


def uebermass_weich(p, auftrag, spalt_schliessen=0.0):
    """PK5: Anfangsdurchdringung tiefer als max(Berührung bis, UEBERMASS_GRENZE·h_Neben) an einem weichen Teil →
    {"tiefe", "ort", "teil" (weiches Bauteil), "gegen", "h"}; sonst None (Metall-Presssitz: wie bisher)."""
    if not np.isfinite(p.spalt_min) or -p.spalt_min <= max(spalt_schliessen, UEBERMASS_GRENZE * p.h_neben):
        return None
    wn, wh = auftrag.bauteile[p.neben_teil].werkstoff, auftrag.bauteile[p.haupt_teil].werkstoff
    teil = p.neben_teil if ist_weich(wn, wh) else (p.haupt_teil if ist_weich(wh, wn) else None)
    if teil is None:
        return None
    return {"tiefe": float(-p.spalt_min), "ort": None if p.spalt_ort is None else [float(x) for x in p.spalt_ort],
            "teil": teil, "gegen": p.haupt_teil if teil == p.neben_teil else p.neben_teil, "h": float(p.h_neben),
            "name": auftrag.bauteile[teil].name}


def spalt_hinweise(p, name, spalt_schliessen):
    """Anfangsdurchdringung und Anfangsspalt melden (Doku 51 § 10.4)."""
    tol = max(spalt_schliessen, 0.01 * p.h_neben, 1e-4)
    out = []
    u = p.uebermass_weich
    if u:                                            # PK5: weiches Teil (Gummi, Kunststoff gegen Metall)
        out.append(f"{name}: Übermaß bis {u['tiefe']:.3g} mm am weichen Teil „{u['name']}“"
                   + (f", bei {_ort(u['ort'])}" if u["ort"] is not None else "")
                   + " – es wird im ersten Rechenschritt schrittweise herausgedrückt (linear über die Schrittzeit, Kraft-Weg "
                   "je Inkrement = Einpressen); Lasten dieses Schritts wirken gleichzeitig. Ist das nicht gewollt, Geometrie "
                   "prüfen.")
    elif p.spalt_min < -tol:
        out.append(f"{name}: Anfangsdurchdringung bis {-p.spalt_min:.3g} mm (Übermaß, z. B. Presssitz) – die Rechnung drückt "
                   "die Bauteile im ersten Schritt auseinander; ist das nicht gewollt, Geometrie prüfen.")
    if p.spalt_min > tol:
        out.append(f"{name}: Anfangsspalt {p.spalt_min:.3g} mm – die Bauteile berühren sich zu Beginn nicht; der Kontakt "
                   "schließt erst unter Last.")
    return out


# ---------------------------------------------------------------------------------------------- Ergebnis
_STAT = re.compile(r"statistics for slave set\s+(\S+),\s*master set\s+(\S+)\s+and time\s+(\S+)", re.I)


def lese_kontaktkraefte(pfad):
    """*CONTACT PRINT CF aus der .dat: [{"neben", "haupt", "zeit", "kraft" (3) N auf die Nebenseite, "moment" (3) um den
    Ursprung, "schwerpunkt" (3), "normale" (3), "flaeche", "normalkraft" (+ = Zug), "schub"}]."""
    out = []
    try:
        with open(pfad, encoding="latin-1") as f:
            zz = f.read().splitlines()
    except OSError:
        return out

    def zahlen(j):
        while j < len(zz) and not zz[j].strip():
            j += 1
        try:
            return [float(v) for v in zz[j].split()], j
        except (ValueError, IndexError):
            return None, j
    for i, z in enumerate(zz):
        m = _STAT.search(z)
        if not m:
            continue
        e = dict(neben=m.group(1).upper(), haupt=m.group(2).upper(), zeit=float(m.group(3)))
        j = i + 1
        for name, n in (("kraft_moment", 6), ("schwerpunkt_normale", 6), ("moment_s", 3), ("flaeche_n_t", 3)):
            while j < len(zz) and (not zz[j].strip() or zz[j].strip()[0].isalpha()):
                j += 1
            v, j = zahlen(j)
            j += 1
            if v is None or len(v) < n:
                break
            e[name] = v[:n]
        if "flaeche_n_t" not in e:
            continue
        out.append(dict(neben=e["neben"], haupt=e["haupt"], zeit=e["zeit"], kraft=e["kraft_moment"][:3],
                        moment=e["kraft_moment"][3:], schwerpunkt=e["schwerpunkt_normale"][:3],
                        normale=e["schwerpunkt_normale"][3:], flaeche=e["flaeche_n_t"][0],
                        normalkraft=e["flaeche_n_t"][1], schub=e["flaeche_n_t"][2]))
    return out


def druck_geglaettet(pr, tri):
    """Kontaktdruck je Knoten der Nebenseite als Flächenmittel der anliegenden Tri6 (Mittel eines Tri6-Felds = Mittel der
    drei Kantenmittelknoten). CalculiX extrapoliert den Druck von den Integrationspunkten auf die Knoten; die Werte
    streuen dabei von Knoten zu Knoten um einige Prozent (Hertz: ±4 % um das richtige Profil, Doku 33 „PR6“), das Mittel
    über eine Elementlage glättet das, ohne die Spitze merklich zu senken (Hertz: (h/b)²/8 ≈ 0,1 %)."""
    v = np.nan_to_num(np.asarray(pr, float))
    t = np.asarray(tri)
    m = v[t[:, 3:6]].mean(axis=1)
    summe = np.zeros(len(v))
    gew = np.zeros(len(v))
    for j in range(6):
        np.add.at(summe, t[:, j], m)
        np.add.at(gew, t[:, j], 1.0)
    out = np.full(len(v), np.nan)
    k = gew > 0
    out[k] = summe[k] / gew[k]
    return out


def flaechen_element(netz, flaechen, werte, n_tets, nur_tragend=True):
    """UK1 (U46), Elementmittelung an Kontaktflächen: Mittel ∫w dA / A je Tri6 der `flaechen` (Tri6-Formfunktionen,
    6-Punkt-Gauß), je Tetraeder über seine Außenseiten flächengewichtet. nur_tragend: nur Seiten mit ∫|w| dA > 0 (an einer
    Kante teilt sich sonst die tragende Seite das Mittel mit der freien Nachbarseite). Elemente ohne solche Seite: 0."""
    out = np.zeros(int(n_tets))
    fl = [n for n in flaechen if n in netz.flaechen_tri and len(netz.flaechen_tri[n])]
    if not fl:
        return out
    tri, N, _, _, wJ = netz.quadratur(fl)
    v = np.nan_to_num(np.asarray(werte, float))[tri]
    integral = np.einsum("kg,gj,kj->k", wJ, N, v)
    A = wJ.sum(axis=1)
    el, _ = netz.elementseiten(fl)
    ok = np.abs(np.einsum("kg,gj,kj->k", wJ, N, np.abs(v))) > 0 if nur_tragend else np.ones(len(A), bool)
    s_int = np.bincount(el[ok], integral[ok], len(out))
    s_a = np.bincount(el[ok], A[ok], len(out))
    m = s_a > 0
    out[m] = s_int[m] / s_a[m]
    return out


FELD_GERICHTET = 0.2    # EX2: |∫p·n dA| / ∫p dA ab dem das Druckfeld als gerichtet gilt (Presssitz ≈ 0, Zahnflanke ≈ 1)
FELD_GLEICH = 1.05      # EX2: Druckfeld bis 5 % über der Kontaktkraft von CalculiX gilt als richtig integriert


def pr_ok(felder):
    return felder.get("nodal_contact_pressure") is not None


def druck_vektor(pr, quadratur):
    """EX2: ∫p·n dA (Vektor, N) über die Nebenseite (Außennormale der Tri6 an den Gaußpunkten)."""
    tri, N, _, n, wJ = quadratur
    v = np.nan_to_num(np.asarray(pr, float))[tri]
    pg = np.einsum("gj,kj->kg", N, v)
    return (pg[..., None] * n * wJ[..., None]).sum(axis=(0, 1))


def druck_integral(pr, quadratur):
    """∫p dA über die Nebenseite (Tri6-Formfunktionen, 6-Punkt-Gauß; quadratur = Netz.quadratur(Flächen))."""
    tri, N, _, _, wJ = quadratur
    v = np.nan_to_num(np.asarray(pr, float))[tri]                    # (k, 6)
    return float(np.einsum("kg,gj,kj->", wJ, N, v))


def flaechen_mit_druck(pr, flaechen_q):
    """EX3: Quadratur nur der Flächen der Nebenseite, die Druck auch in ihrem Inneren tragen. CalculiX extrapoliert den Druck
    der tragenden Flanke auf ihre Kantenknoten; die angrenzenden Flächen (Gewindespitze, -grund) zählen ihn sonst mit ihrer
    eigenen Normale mit (Spindel: 14,5 % von ∫p dA auf Flächen mit 7 … 19 % gedrückten Knoten, nur Kanten). Liegt der Druck
    überall nur auf geteilten Kanten (Kante trägt), bleiben alle Flächen. flaechen_q: [(Nummer, Quadratur)]. Rückgabe
    Quadratur (zusammengefügt) oder None (keine Auswahl nötig)."""
    if not flaechen_q or len(flaechen_q) < 2 or pr is None:
        return None
    v = np.nan_to_num(np.asarray(pr, float))
    zahl = {}
    for _, q in flaechen_q:
        for k in np.unique(q[0]):
            zahl[int(k)] = zahl.get(int(k), 0) + 1
    gezaehlt = []
    for _, q in flaechen_q:
        kn = np.unique(q[0])
        innen = np.array([zahl[int(k)] == 1 for k in kn], bool)
        if np.any((v[kn] > 0) & innen):
            gezaehlt.append(q)
    if not gezaehlt or len(gezaehlt) == len(flaechen_q):
        return None
    return tuple(np.concatenate([q[i] for q in gezaehlt]) if i != 1 else gezaehlt[0][1] for i in range(5))


def zusammenfassung(p, kraefte, zeit, felder, neben_tri, quadratur=None, flaechen_q=None):
    """Kontaktgrößen eines Paars zur Zeit `zeit` (wie contact summary im Rapid-Modus): normal_force (Druck positiv;
    mit ebener Seite die Kraft der Hauptseite in Druckrichtung, sonst ∫p dA), friction_force (Schub in der Druckebene;
    reibungsfrei 0), max_pressure (Maximum des über eine Elementlage geglätteten Drucks, druck_geglaettet), Knoten
    geschlossen/haftend/gleitend."""
    neben_knoten = np.unique(neben_tri)
    e = [c for c in kraefte if c["neben"] == f"KN{p.index}" and abs(c["zeit"] - zeit) <= 1e-6 * max(1.0, abs(zeit))]
    # PK1, Rollentausch: Kraft des umgekehrten Paars (auf die Fläche der Hauptseite) mit umgekehrtem Vorzeichen
    e += [dict(c, haupt=c["neben"], kraft=[-v for v in c["kraft"]], normale=[-v for v in c["normale"]])
          for c in kraefte if c["neben"].startswith(f"KU{p.index}_") and abs(c["zeit"] - zeit) <= 1e-6 * max(1.0, abs(zeit))]
    if len({c["haupt"] for c in e}) > 1:                # PK1: Paare je Hauptfläche → Summe (je Hauptfläche der letzte Block)
        je = {c["haupt"]: c for c in e}
        fl = sum(c["flaeche"] for c in je.values())
        e = [dict(kraft=list(np.sum([c["kraft"] for c in je.values()], axis=0)), flaeche=fl,
                  normalkraft=sum(c["normalkraft"] for c in je.values()), schub=sum(c["schub"] for c in je.values()),
                  normale=list(np.sum([np.asarray(c["normale"]) * c["flaeche"] for c in je.values()], axis=0)
                               / max(fl, 1e-300)))]
    out = dict(index=p.index, art=p.art, normal_force=math.nan, friction_force=math.nan, max_pressure=math.nan,
               kraft=None, flaeche_kontakt=math.nan)
    if e:
        F = np.asarray(e[-1]["kraft"], float)
        n0 = np.asarray(p.normale, float)
        if np.linalg.norm(n0) > 0.5:                             # ebene Seite: Kraftvektor in Druck- und Schubanteil
            fn = float(F @ n0)
            out.update(normal_force=fn, friction_force=float(np.linalg.norm(F - fn * n0)))
        else:
            # beide gekrümmt: Normalkraft = ∫p dA (Tri6-Quadratur der Knotendrücke; Presssitz −0,2 %, die Summe von
            # CalculiX ist dort die Resultierende auf eine nicht normierte mittlere Normale, −19 %). ∫p dA ist nie kleiner
            # als die Resultierende |F·n̂|; liegt die Knotenquadratur darunter (wenige Kontaktpunkte, Rundung auf Kante:
            # Schnapphaken 2,3 statt 4,0 N), gilt die Summe von CalculiX. Reibkraft = Schub von CalculiX (Gleiten:
            # Schub/Normal = μ auf 10⁻⁴ je Inkrement, Doku 33 „PR6“)
            nm = float(np.linalg.norm(e[-1]["normale"])) or 1.0
            f_res = abs(float(e[-1]["normalkraft"])) / nm
            pr = felder.get("nodal_contact_pressure")
            f_int = druck_integral(pr, quadratur) if pr is not None and quadratur is not None else 0.0
            out["druck_integral"] = f_int
            # EX2 (N168): der Knotendruck von CalculiX, über die Tri6 integriert, zählt eine Berührzone schmaler als ein
            # Element (Zahnflanke, Kolben in Bohrung) mehrfach: Kolben ∫p·n dA 1 969 N gegen Kontaktkraft 510 N (×3,9),
            # Zahnwelle ×14, Zahnradpaar ×54. EX3 (Entscheid, „Normalkraft (Summe)“): ist das Feld gerichtet
            # (|∫p·n dA| ≥ FELD_GERICHTET·∫p dA, nicht Presssitz), gibt das Druckbild nur Verteilung und Richtungen, der
            # Betrag kommt vom Normalanteil der Kontaktkraft von CalculiX: Summe = ∫p dA · F_N / |∫p·n dA| mit
            # F_N = √(|F|² − F_Reib²) – Spindel |F|/0,962, Zahnrad |F|, Kolben 1 974 · 500 / 1 969 N. Vorher nur bei
            # |∫p·n dA| > 1,05·|F| und mit |F| samt Reibung (Kolben 511 statt 500 N); verworfen: Knotenkräfte der
            # Nebenseite aus Gaußpunktspannungen (Spindel +12 … +19 %, Zahnrad −13 %, Doku 33 „EX3“ Nr. 13)
            # EX3: Kantendruck auf Nachbarflächen nicht mitzählen – nur bei gerichtetem Feld (Gewinde, Flanke); beim Presssitz
            # (ungerichtet) gilt ∫p dA über alle Flächen (P17 mit der Regel −2,50 %, ohne −0,21 %)
            q_t = None
            if pr is not None and quadratur is not None and f_int > 0 and \
                    np.linalg.norm(druck_vektor(pr, quadratur)) >= FELD_GERICHTET * f_int:
                q_t = flaechen_mit_druck(pr, flaechen_q)
            if q_t is not None:
                out["druck_integral_alle"] = f_int
                f_int = druck_integral(pr, q_t)
                out["druck_integral"] = f_int
            q_r = q_t if q_t is not None else quadratur
            if f_int > 0 and pr is not None and quadratur is not None:
                R = np.linalg.norm(druck_vektor(pr, q_r))
                Fb = float(np.linalg.norm(F))
                Fr = 0.0 if p.art == "frictionless" else min(abs(float(e[-1]["schub"])) / nm, Fb)
                Fn = math.sqrt(max(Fb * Fb - Fr * Fr, 0.0))
                # nur wenn das Druckbild merklich (> 5 %) von der Kontaktkraft abweicht – sonst gilt ∫p dA (P17 Presssitz im
                # Viertelmodell, gerichtet, |∫p·n dA| / F_N = 1,023: ∫p dA −0,21 % gegen Lamé, umgerechnet −2,50 %)
                if R >= FELD_GERICHTET * f_int and Fn > 0 and not (1.0 / FELD_GLEICH <= R / Fn <= FELD_GLEICH):
                    out["druck_faktor"] = R / Fn
                    f_int = f_int * Fn / R
            out.update(normal_force=max(f_int, f_res), friction_force=float(e[-1]["schub"]) / nm * (max(f_int, f_res) / f_res
                                                                                                if f_res > 0 else 1.0))
        if p.art == "frictionless":                              # Schubanteil nur aus der Neigung der Nebenseite
            out["friction_force"] = 0.0
        out.update(kraft=F.tolist(), flaeche_kontakt=float(e[-1]["flaeche"]))
        out["kraft_resultierende"] = float(np.linalg.norm(F))
        # EX3 (Entscheid): Anzeige „Normalkraft (Summe)“ = normal_force (Summe der senkrechten Anteile),
        # daneben „resultierende Kontaktkraft“ = |F| (CalculiX CF, wie die Lagerkräfte). Vorher (EX2) zeigte „Normalkraft“
        # bei gerichtetem Feld |F|.
        out["normal_anzeige"] = float(out["normal_force"])
    pr = felder.get("nodal_contact_pressure")
    tau = felder.get("nodal_contact_shear")
    if pr is not None and tau is not None and quadratur is not None:
        # Coulomb-Prüfung: ∫|τ| dA / ∫p dA (= μ, wenn alle geschlossenen Punkte gleiten; die Reibkraft als Vektorsumme ist
        # kleiner, wenn die Gleitrichtungen streuen – Überlappstoß 0,1985, Doku 33 „PR6“)
        p_int = druck_integral(pr, quadratur)
        if p_int > 0:
            out["reib_verhaeltnis"] = druck_integral(tau, quadratur) / p_int
    if pr is not None and len(neben_knoten):
        v = druck_geglaettet(pr, neben_tri)[neben_knoten]
        if np.isfinite(v).any():
            out["max_pressure"] = float(np.nanmax(v))
            out["max_pressure_knoten"] = float(np.nanmax(np.asarray(pr, float)[neben_knoten]))
    st = felder.get("nodal_contact_status")
    if st is not None and len(neben_knoten):
        s = np.asarray(st, float)[neben_knoten]
        out.update(knoten_geschlossen=int(np.sum(s >= 1)), knoten_gleitend=int(np.sum(s == 2)),
                   knoten_haftend=int(np.sum(s == 1)))
    return out


def status_feld(felder, paare_, neben_knoten, n):
    """Kontaktstatus je Knoten der Nebenseiten: 0 offen, 1 haftet, 2 gleitet, 3 geschlossen (reibungsfrei bzw. ohne
    Abheben); andere Knoten NaN. Gleiten: Schub ≥ (1 − 10⁻³)·μ·p (Coulomb-Grenze erreicht)."""
    p = felder.get("nodal_contact_pressure")
    if p is None:
        return None
    p = np.asarray(p, float)
    t = np.asarray(felder.get("nodal_contact_shear", np.zeros(n)), float)
    out = np.full(n, np.nan)
    for pa, kn in zip(paare_, neben_knoten):
        pk, tk = np.nan_to_num(p[kn]), np.nan_to_num(t[kn])
        zu = pk > 0.0
        if pa.art == "frictional" and pa.mu > 0:
            s = np.where(zu, np.where(tk >= (1.0 - 1e-3) * pa.mu * pk, 2.0, 1.0), 0.0)
        else:
            s = np.where(zu | (pa.art == "no_separation"), 3.0, 0.0)
        out[kn] = s
    return out


# ---------------------------------------------------------------------------------------------- Spaltprüfung (PK1)
SPALT_H = 0.1           # Druck über einem wahren Spalt von mehr als 0,1·h_Neben gilt als falsch getragen …
SPALT_ANTEIL = 0.05     # … und wird gemeldet, wenn er mehr als 5 % der Kontaktkraft trägt (Doku 51 § 10.5; richtige
#                         Kontakte bis 3,4 % – auf die Knoten extrapolierter Druck neben einer Rundung –, Fehler 39–100 %)
_TEILUNG = 4            # Tri6 der Gegenseite in 4² ebene Teildreiecke (Sehnenfehler bei r 0,2 und Kante 0,3: 0,003 mm)


def _teildreiecke(X, tri, n=_TEILUNG):
    """Tri6 (k,6) an den Knotenlagen X in n² ebene Teildreiecke zerlegen (quadratische Abbildung an den Gitterpunkten).
    Rückgabe: Ecken (k·n², 3, 3), Nummer des Tri6 je Teildreieck. Umlaufsinn wie das Tri6."""
    from src.praezise.inp_schreiben import _tri6_form
    rs = [(i / n, j / n) for j in range(n + 1) for i in range(n + 1 - j)]
    nr = {(round(r * n), round(s * n)): a for a, (r, s) in enumerate(rs)}
    N = np.array([_tri6_form(r, s)[0] for r, s in rs])                  # (g, 6)
    P = np.einsum("gj,kjc->kgc", N, X[tri])                             # (k, g, 3)
    teile = []
    for j in range(n):
        for i in range(n - j):
            teile.append((nr[(i, j)], nr[(i + 1, j)], nr[(i, j + 1)]))
            if i + j < n - 1:
                teile.append((nr[(i + 1, j)], nr[(i + 1, j + 1)], nr[(i, j + 1)]))
    t = np.array(teile)
    return P[:, t].reshape(-1, 3, 3), np.repeat(np.arange(len(tri)), len(t))


def _naechster_punkt(P, A, B, C):
    """Nächster Punkt der Dreiecke (A, B, C) zu den Punkten P (alle (m,3), elementweise; Regionen der Ecken, Kanten und
    des Inneren)."""
    def dot(u, v):
        return np.einsum("ij,ij->i", u, v)
    ab, ac, ap, bp, cp = B - A, C - A, P - A, P - B, P - C
    d1, d2, d3, d4, d5, d6 = dot(ab, ap), dot(ac, ap), dot(ab, bp), dot(ac, bp), dot(ab, cp), dot(ac, cp)
    va, vb, vc = d3 * d6 - d5 * d4, d5 * d2 - d1 * d6, d1 * d4 - d3 * d2
    with np.errstate(divide="ignore", invalid="ignore"):
        den = va + vb + vc
        den = np.where(np.abs(den) > 1e-300, den, 1e-300)
        Q = A + ab * (vb / den)[:, None] + ac * (vc / den)[:, None]                         # Inneres
        m = (va <= 0) & (d4 - d3 >= 0) & (d5 - d6 >= 0)                                      # Kante BC
        w = (d4 - d3) / np.where(m, (d4 - d3) + (d5 - d6), 1.0)
        Q = np.where(m[:, None], B + (C - B) * w[:, None], Q)
        m = (vb <= 0) & (d2 >= 0) & (d6 <= 0)                                                # Kante AC
        w = d2 / np.where(m, d2 - d6, 1.0)
        Q = np.where(m[:, None], A + ac * w[:, None], Q)
        Q = np.where(((d6 >= 0) & (d5 <= d6))[:, None], C, Q)                                # Ecke C
        m = (vc <= 0) & (d1 >= 0) & (d3 <= 0)                                                # Kante AB
        w = d1 / np.where(m, d1 - d3, 1.0)
        Q = np.where(m[:, None], A + ab * w[:, None], Q)
        Q = np.where(((d3 >= 0) & (d4 <= d3))[:, None], B, Q)                                # Ecke B
        Q = np.where(((d1 <= 0) & (d2 <= 0))[:, None], A, Q)                                 # Ecke A
    return Q


def wahrer_abstand(P, X, tri, aussen, rand=None, lot=False):
    """Abstand der Punkte P (m,3) zur Fläche aus den Tri6 `tri` an den Knotenlagen X (verformt), mit Vorzeichen: positiv
    außerhalb des Körpers (Seite der Außennormale), negativ innen. aussen: ±1 je Tri6 (Umlaufsinn → Außennormale).
    rand (mm): nur Dreiecke im Hüllquader der Punkte ± rand; weiter entfernte Punkte bekommen +inf.
    Tri6 fein abtasten (ebene Teildreiecke), KD-Baum der Schwerpunkte, genauer Abstand zu den 24 nächsten.
    lot=True: zusätzlich je Punkt, ob das Lot auf die Fläche innerhalb der Dreiecke fällt (nicht über deren Rand hinaus)."""
    from scipy.spatial import cKDTree
    P = np.asarray(P, float)
    out = np.full(len(P), np.inf)
    if not len(P) or not len(tri):
        return (out, np.zeros(len(P), bool)) if lot else out
    if rand is not None:
        lo, hi = P.min(axis=0) - rand, P.max(axis=0) + rand
        xt = X[tri]
        sel = np.all((xt.max(axis=1) >= lo) & (xt.min(axis=1) <= hi), axis=1)
        tri, aussen = tri[sel], np.asarray(aussen)[sel]
        if not len(tri):
            return (out, np.zeros(len(P), bool)) if lot else out
    E, k_tri = _teildreiecke(X, tri)
    nv = np.cross(E[:, 1] - E[:, 0], E[:, 2] - E[:, 0]) * np.asarray(aussen, float)[k_tri, None]
    nv /= np.maximum(np.linalg.norm(nv, axis=1), 1e-300)[:, None]
    k = min(24, len(E))
    _, j = cKDTree(E.mean(axis=1)).query(P, k=k)
    j = j.reshape(len(P), k)
    Pk = np.repeat(P, k, axis=0)
    jj = j.ravel()
    Q = _naechster_punkt(Pk, E[jj, 0], E[jj, 1], E[jj, 2])
    v = Pk - Q
    d = np.linalg.norm(v, axis=1).reshape(len(P), k)
    s = np.einsum("ij,ij->i", v, nv[jj]).reshape(len(P), k)
    dmin = d.min(axis=1)
    # Vorzeichen: unter den gleich nahen Teildreiecken (Kante/Ecke) die größte Projektion auf die Außennormale – an einer
    # konvexen Kante liegt der Punkt außen, wenn er vor einer der beiden Flächen liegt
    gleich = d <= dmin[:, None] * (1.0 + 1e-6) + 1e-12
    innen = np.where(gleich, s, -np.inf).max(axis=1) < 0.0
    out = np.where(innen, -dmin, dmin)
    if rand is not None:
        out[dmin > rand] = np.inf
    if lot:                                  # Lot innerhalb: Verbindung zum nächsten Punkt steht senkrecht auf dem Dreieck
        senkrecht = np.abs(s) >= 0.99 * d
        return out, np.where(gleich, senkrecht, False).any(axis=1) | (dmin <= 1e-12)
    return out


@dataclass
class SpaltPruefung:
    """Vorbereitete Spaltprüfung eines Kontaktpaars (Gegenseite = alle Flächen des Hauptbauteils, Nebenseite = Tri6 der
    Kontaktfläche)."""
    paar: Paar
    haupt_tri: np.ndarray
    haupt_aussen: np.ndarray
    neben_tri: np.ndarray
    grenze: float                             # mm, 0,1·h_Neben
    rand: float                               # mm, Suchrand um die Druckknoten
    haupt_fl: np.ndarray = None               # Programmfläche je Tri6 der Gegenseite


def spalt_vorbereiten(p, netz, auftrag):
    """Spaltprüfung eines Paars vorbereiten (einmal je Lastfall); None, wenn das Hauptbauteil keine Flächen im Netz hat."""
    fl, tri, aussen = _gegenseite(netz, auftrag, p.haupt_teil)
    if not fl:
        return None
    grenze = SPALT_H * float(p.h_neben)
    return SpaltPruefung(paar=p, haupt_tri=tri, haupt_aussen=aussen, neben_tri=netz.tri6(p.flaechen_neben),
                         grenze=grenze, rand=max(4.0 * float(p.h_haupt), 4.0 * float(p.h_neben), 50.0 * grenze),
                         haupt_fl=np.concatenate([np.full(len(netz.flaechen_tri[n]), n, np.int64) for n in fl]))


def spalt_je_knoten(sp, X, knoten):
    """XS1 (N99/N100): wahrer Spalt (mm, negativ = Eindringung) der Nebenknoten `knoten` zu den Kontaktflächen der Hauptseite
    (nur die Flächen des Paars, verformt X) und ob dort ein Partner gegenübersteht: Lot fällt innerhalb der Gegenfläche und
    Abstand höchstens der Suchabstand des Paars. CalculiX schreibt für den Spalt (COPEN) an offenen Knoten 0 und an allen
    übrigen Knoten ebenfalls 0 – als Bild war das „Spalt 0“ überall (auch am Gegenstück). Rückgabe (Spalt, Partner)."""
    kn = np.asarray(knoten, dtype=np.int64)
    p = sp.paar
    sel = np.isin(sp.haupt_fl, np.asarray(p.flaechen_haupt, dtype=np.int64))
    if not sel.any() or not len(kn):
        return np.full(len(kn), np.nan), np.zeros(len(kn), bool)
    such = float(getattr(p, "such", 0.0) or 0.0) or float(sp.rand)
    g, lot = wahrer_abstand(X[kn], X, sp.haupt_tri[sel], np.asarray(sp.haupt_aussen)[sel], rand=such, lot=True)
    partner = lot & np.isfinite(g) & (np.abs(g) <= such)
    return np.where(np.isfinite(g), g, np.nan), partner


def knoten_normalen(X, tri, aussen):
    """Außennormale je Knoten (flächengewichtet aus den anliegenden Tri6, Ecken), Nullvektor für Knoten ohne Dreieck."""
    tri = np.asarray(tri, dtype=np.int64)
    n = np.cross(X[tri[:, 1]] - X[tri[:, 0]], X[tri[:, 2]] - X[tri[:, 0]]) * np.asarray(aussen, float)[:, None]
    nv = np.zeros((len(X), 3))
    for j in range(6):
        np.add.at(nv, tri[:, j], n)
    return nv / np.maximum(np.linalg.norm(nv, axis=1), 1e-300)[:, None]


def spalt_flaechen(sp, X, neben_tri, neben_aussen):
    """XS1 (N99, Anwender „da fehlt auch eine Fläche“): Spalt an ALLEN Außenflächen des Nebenbauteils gegen alle Flächen
    des Hauptbauteils – auch an Flächen, die erst unter Last einer Gegenfläche gegenüberstehen (P18: Rastfläche der Nase
    nach dem Überschnappen; sie ist keine Kontaktfläche, weil sie zu Beginn vom Block weg zeigt). Ein Knoten bekommt einen
    Spalt, wenn das Lot innerhalb der Gegenfläche fällt, der Abstand höchstens der Suchabstand ist und die Gegenfläche in
    Richtung seiner Außennormale liegt (Punkt + Spalt · Normale trifft die Gegenfläche auf 20 % genau). Rückgabe
    (Knoten, Spalt, Partner)."""
    p = sp.paar
    kn = np.unique(np.asarray(neben_tri, dtype=np.int64))
    if not len(kn) or not len(sp.haupt_tri):
        return kn, np.full(len(kn), np.nan), np.zeros(len(kn), bool)
    such = float(getattr(p, "such", 0.0) or 0.0) or float(sp.rand)
    g, lot = wahrer_abstand(X[kn], X, sp.haupt_tri, sp.haupt_aussen, rand=such, lot=True)
    ok = lot & np.isfinite(g) & (np.abs(g) <= such)
    nv = knoten_normalen(X, neben_tri, neben_aussen)[kn]
    gegen = np.zeros(len(kn), bool)
    if ok.any():
        P2 = X[kn[ok]] + np.nan_to_num(g[ok])[:, None] * nv[ok]
        d2 = np.abs(wahrer_abstand(P2, X, sp.haupt_tri, sp.haupt_aussen, rand=such))
        gegen[ok] = d2 <= 0.2 * np.abs(g[ok]) + 0.02 * float(p.h_neben)
    return kn, np.where(np.isfinite(g), g, np.nan), ok & gegen


def spalt_pruefen(sp, X, druck):
    """Spaltprüfung eines Ausgabezeitpunkts: wahrer Abstand jedes Druckknotens der Nebenseite (p > 0) zur verformten
    Gegenseite (X = Knoten + u). Kraft je Knoten p·A/6 aus den anliegenden Tri6 (verformt). Rückgabe dict: spalt_anteil
    (Kraftanteil über einem Spalt > grenze), spalt_kraft, spalt_kraft_ges (N), spalt_max (mm, größter Spalt eines
    Druckknotens, höchstens der Suchrand), spalt_knoten (0-basiert, Knoten mit der größten Kraft über Spalt;
    −1 ohne), spalt_n (Zahl der Druckknoten über Spalt), spalt_grenze, spalt_n_rundung (PK5: Knoten, deren Spalt die
    Rundung der Nebenseite neben einem anliegenden Nachbarn erklärt – sie zählen nicht als Kraft über Spalt)."""
    tri = sp.neben_tri
    pr = np.nan_to_num(np.asarray(druck, float))
    A = 0.5 * np.linalg.norm(np.cross(X[tri[:, 1]] - X[tri[:, 0]], X[tri[:, 2]] - X[tri[:, 0]]), axis=1)
    fl = np.zeros(len(X))
    for j in range(6):
        np.add.at(fl, tri[:, j], A / 6.0)
    kn = np.unique(tri)
    kn = kn[pr[kn] > 0.0]
    out = dict(spalt_anteil=0.0, spalt_kraft=0.0, spalt_kraft_ges=0.0, spalt_max=0.0, spalt_knoten=-1, spalt_n=0,
               spalt_grenze=float(sp.grenze), spalt_n_rundung=0)
    if not len(kn):
        return out
    f = pr[kn] * fl[kn]
    g = wahrer_abstand(X[kn], X, sp.haupt_tri, sp.haupt_aussen, rand=sp.rand)
    ueber = g > sp.grenze
    if ueber.any():                                  # PK5: Spalt aus der Rundung der Nebenseite erklärt?
        erklaert = _rundung_erklaert(tri, X, kn, g, ueber, sp.grenze)
        out["spalt_n_rundung"] = int(erklaert.sum())
        ueber &= ~erklaert
    F = float(f.sum())
    out.update(spalt_kraft_ges=F, spalt_max=float(min(np.max(g), sp.rand)), spalt_n=int(ueber.sum()))
    if ueber.any() and F > 0:
        out.update(spalt_anteil=float(f[ueber].sum() / F), spalt_kraft=float(f[ueber].sum()),
                   spalt_knoten=int(kn[ueber][np.argmax(f[ueber])]))
    return out


UEBERMASS_REST = 0.25   # PK5: nach dem ersten Schritt höchstens 25 % des Übermaßes (bzw. 0,1·h) Durchdringung übrig


def uebermass_rest(sp, X):
    """PK5: tiefste Durchdringung aller Knoten der Nebenseite in die verformte Gegenseite (X = Knoten + u), wahrer
    Abstand wie die Spaltprüfung. Rückgabe dict: uebermass_rest (mm, ≥ 0), uebermass_knoten (0-basiert, −1 ohne)."""
    kn = np.unique(sp.neben_tri)
    g = wahrer_abstand(X[kn], X, sp.haupt_tri, sp.haupt_aussen, rand=sp.rand)
    g = np.where(np.isfinite(g), g, 0.0)
    i = int(np.argmin(g))
    return dict(uebermass_rest=float(max(-g[i], 0.0)), uebermass_knoten=int(kn[i]) if g[i] < 0.0 else -1)


KONTAKT_BETA_TEXT = ("Kontakt in Exact (Betastadium): Die Kontaktrechnung in Exact ist noch im Betastadium. Das Netz muss unter "
                     "Umständen nachverfeinert werden: „Grob“ reicht für Kontaktspannungen nicht aus, „Mittel“ ist deutlich "
                     "besser. Kontaktspannungen bitte kritisch prüfen.")


def beta_hinweis(kontakt_arten):
    """N206: Hinweistext, wenn die Rechnung mechanischen Kontakt (Abheben, Reibung, ohne Abheben) enthält, sonst None.
    `kontakt_arten`: Arten der Kontakte (bonded | no_separation | frictionless | frictional; Verbund und Wärmefuge zählen nicht)."""
    return KONTAKT_BETA_TEXT if any(a not in (None, "bonded", "thermal") for a in kontakt_arten) else None


def uebermass_hinweise(paare, je, auftrag, netz):
    """PK5: Hinweis, wenn das Übermaß eines weichen Teils am Ende des ersten Programmschritts nicht herausgedrückt ist
    (Rest > max(UEBERMASS_REST·Übermaß, SPALT_H·h)): Ort, Größe, Abhilfe. je = Programmgrößen je Ausgabezeitpunkt."""
    out = []
    ende1 = [pf for pf in je if pf.get("schritt") == 1]
    if not ende1:
        return out
    pf = ende1[-1]
    for p in paare:
        u = p.uebermass_weich
        z = ((pf.get("contact_summary") or [None] * (p.index + 1))[p.index] or {}) if u else {}
        rest = z.get("uebermass_rest")
        if rest is None or rest <= max(UEBERMASS_REST * u["tiefe"], SPALT_H * u["h"]):
            continue
        k = auftrag.kontakte[p.index]
        name = f"Kontakt „{auftrag.bauteile[k.bauteil_a].name}“ ↔ „{auftrag.bauteile[k.bauteil_b].name}“"
        kn = z.get("uebermass_knoten", -1)
        ort = f" bei {_ort(netz.knoten[kn])}" if 0 <= kn < len(netz.knoten) else ""
        out.append(f"{name}: Übermaß nicht herausgedrückt – am Ende von Schritt 1 steckt die Nebenseite noch {rest:.3g} mm "
                   f"in der Gegenseite{ort} (anfangs {u['tiefe']:.3g} mm). " + UEBERMASS_ABHILFE)
    return out


UEBERMASS_ABHILFE = ("Abhilfe: Übermaß in der Geometrie prüfen bzw. verkleinern (tiefer als die halbe Wanddicke des weichen "
                     "Teils lässt es sich nicht herausdrücken) oder das Gegenstück mit Spalt zeichnen und per Verschiebung "
                     "einfahren; Netz an der Kontaktfläche feiner (mehrere Elemente über die Tiefe des Übermaßes); Lasten von Schritt 1 in einen späteren Schritt "
                     "legen.")


def uebermass_ursache(schreiber, auftrag, tau):
    """PK5: (Ursache, Abhilfe), wenn die Rechnung im ersten Rechenschritt (Vorschritt bzw. Schritt 1) nicht konvergiert und ein
    weiches Teil Übermaß hat – sonst None. tau = erreichter Anteil des Schritts (das Übermaß ist bis dahin zu tau
    herausgedrückt)."""
    for p in getattr(schreiber, "paare", None) or []:
        u = p.uebermass_weich
        if not u:
            continue
        k = auftrag.kontakte[p.index]
        name = f"„{auftrag.bauteile[k.bauteil_a].name}“ ↔ „{auftrag.bauteile[k.bauteil_b].name}“"
        ort = f" bei {_ort(u['ort'])}" if u["ort"] is not None else ""
        return (f"Das Übermaß von {u['tiefe']:.3g} mm am weichen Teil „{u['name']}“ (Kontakt {name}{ort}) lässt sich nicht "
                f"herausdrücken: bis hierher {100 * tau:.0f} % herausgedrückt, Rest {(1 - tau) * u['tiefe']:.3g} mm.",
                UEBERMASS_ABHILFE[len("Abhilfe: "):])
    return None


RUNDUNG_FAKTOR = 1.5    # PK5: Spalt bis 1,5 × (Kreisbogen zum anliegenden Nachbarknoten) gilt als Rundung der Nebenseite


def _rundung_erklaert(tri, X, kn, g, ueber, grenze):
    """PK5: Druckknoten über einem Spalt > grenze, deren Spalt die Rundung der Nebenseite erklärt (je Knoten bool, Reihenfolge
    wie kn). CalculiX extrapoliert den Druck auf alle Knoten der berührenden Tri6; auf einer Rundung liegt der Nachbar eines
    anliegenden Knotens um den Kreisbogen R·(1 − cos θ) ≈ c·θ/2 neben der Gegenfläche (c Abstand, θ Winkel der Normalen) –
    bei grobem Netz auf starker Rundung mehr als 0,1·h (O-Ring P20: h = 0,34 mm, R = 2 mm, Doku 33 „PK5“). Erklärt ist ein
    Knoten, wenn ein Nachbar in einem gemeinsamen Tri6 anliegt (Spalt ≤ grenze) und g ≤ grenze + RUNDUNG_FAKTOR·c·θ/2. Ohne
    anliegenden Nachbarn (abgehoben) oder auf ebener Nebenseite (θ = 0, Kante der Gegenseite überfahren) bleibt er gemeldet."""
    out = np.zeros(len(kn), bool)
    pos = {int(k): i for i, k in enumerate(kn)}
    # Knotennormalen der Nebenseite (verformt): Mittel der Eckdreieck-Normalen der anliegenden Tri6 – ohne Vorzeichen (der
    # Umlaufsinn der Tri6 ist nicht einheitlich): jede Normale zur ersten des Knotens ausgerichtet, Winkel über |n_i·n_j|
    nv = np.cross(X[tri[:, 1]] - X[tri[:, 0]], X[tri[:, 2]] - X[tri[:, 0]])
    nv /= np.maximum(np.linalg.norm(nv, axis=1), 1e-300)[:, None]
    nk = {}
    for t, row in enumerate(tri):
        for k in row:
            nk.setdefault(int(k), []).append(t)

    def normale(k):
        m = nv[nk[k]]
        m = m * np.where(m @ m[0] < 0.0, -1.0, 1.0)[:, None]
        n = m.sum(axis=0)
        return n / max(np.linalg.norm(n), 1e-300)
    for i in np.nonzero(ueber)[0]:
        k = int(kn[i])
        n_i = normale(k)
        for t in nk[k]:
            for j in tri[t]:
                j = int(j)
                if j == k or j not in pos or g[pos[j]] > grenze:
                    continue
                theta = float(np.arccos(np.clip(abs(n_i @ normale(j)), 0.0, 1.0)))
                if g[i] <= grenze + RUNDUNG_FAKTOR * 0.5 * float(np.linalg.norm(X[k] - X[j])) * theta:
                    out[i] = True
                    break
            if out[i]:
                break
    return out


KNICK_GRAD = 20.0       # Kante der Gegenseite gilt als scharf ab 20° Knick der Außennormalen (konvex)


def scharfe_kante(sp, X, punkt, spalt):
    """Scharfe konvexe Kante der Gegenseite (Knick der Außennormalen benachbarter Dreiecke > KNICK_GRAD), über die ein
    Druckknoten mit wahrem Spalt `spalt` hinausgeglitten ist: der Knoten liegt (fast) in der Verlängerung einer der beiden
    Flächen (Ebenenabstand ≤ 0,2·Spalt) und höchstens 4·Spalt von der Kante entfernt (Knick ≥ 20° → Weg hinter der Kante
    ≤ Spalt/tan 20° = 2,7·Spalt). Verformte Lage X = Knoten + u. Rückgabe: (Mittelpunkt der Dreieckskante (3,), Knick in °)
    oder None. Dritter Wert: Programmfläche, in deren Verlängerung der Knoten liegt (−1 unbekannt)."""
    return _kante_bei(_scharfe_kanten(sp, X), punkt, spalt)


def _scharfe_kanten(sp, X):
    """Scharfe konvexe Dreieckskanten der verformten Gegenseite (einmal je Zustand): dict mit Mittelpunkt, Richtung,
    Länge, Knick, Normalen, Schwerpunkten und Programmfläche der beiden Dreiecke."""
    ecken = sp.haupt_tri[:, :3]
    nv = np.cross(X[ecken[:, 1]] - X[ecken[:, 0]], X[ecken[:, 2]] - X[ecken[:, 0]]) * sp.haupt_aussen[:, None]
    nv /= np.maximum(np.linalg.norm(nv, axis=1), 1e-300)[:, None]
    kant = np.sort(np.stack([ecken[:, [0, 1]], ecken[:, [1, 2]], ecken[:, [2, 0]]], axis=1).reshape(-1, 2), axis=1)
    dreieck = np.repeat(np.arange(len(ecken)), 3)
    ordnung = np.lexsort((kant[:, 1], kant[:, 0]))
    k_s, d_s = kant[ordnung], dreieck[ordnung]
    paar = np.nonzero(np.all(k_s[1:] == k_s[:-1], axis=1))[0]            # Kanten mit zwei Dreiecken
    t1, t2, k = d_s[paar], d_s[paar + 1], k_s[paar]
    knick = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", nv[t1], nv[t2]), -1.0, 1.0)))
    mitte = 0.5 * (X[k[:, 0]] + X[k[:, 1]])
    s2 = X[ecken[t2]].mean(axis=1)                                      # Schwerpunkt des zweiten Dreiecks
    konvex = np.einsum("ij,ij->i", s2 - mitte, nv[t1]) < 0.0            # liegt hinter der Ebene des ersten → konvex
    sel = (knick > KNICK_GRAD) & konvex
    t1, t2, k, knick, mitte = t1[sel], t2[sel], k[sel], knick[sel], mitte[sel]
    e = X[k[:, 1]] - X[k[:, 0]]
    lk = np.linalg.norm(e, axis=1)
    e /= np.maximum(lk, 1e-300)[:, None]
    fl = sp.haupt_fl if sp.haupt_fl is not None else np.full(len(ecken), -1, np.int64)
    return dict(mitte=mitte, e=e, lk=lk, knick=knick, knoten=k,
                seiten=[(nv[t], X[ecken[t]].mean(axis=1), fl[t]) for t in (t1, t2)])


def _kante_bei(kanten, punkt, spalt):
    """Kante aus _scharfe_kanten, über die der Punkt mit wahrem Spalt `spalt` hinausgeglitten ist (siehe scharfe_kante)."""
    if not len(kanten["mitte"]):
        return None
    punkt = np.asarray(punkt, float)
    mitte, e, lk = kanten["mitte"], kanten["e"], kanten["lk"]
    d = np.linalg.norm(mitte - punkt, axis=1)
    v = punkt - mitte
    laengs = np.abs(np.einsum("ij,ij->i", v, e))
    eben = np.full(len(mitte), np.inf)
    flaeche = np.full(len(mitte), -1, np.int64)
    for n, s, fl in kanten["seiten"]:       # in der Verlängerung von Fläche t: Ebenenabstand klein, jenseits der Kante
        b = np.cross(e, n)
        b *= np.where(np.einsum("ij,ij->i", s - mitte, b) > 0, -1.0, 1.0)[:, None]
        en = np.abs(np.einsum("ij,ij->i", v, n))
        gut = (en <= 0.2 * float(spalt)) & (np.einsum("ij,ij->i", v, b) > 0.0) & (laengs <= 0.75 * lk) & (en < eben)
        eben = np.where(gut, en, eben)
        flaeche = np.where(gut, fl, flaeche)
    sel = np.nonzero((d <= 4.0 * float(spalt)) & np.isfinite(eben))[0]
    if not len(sel):
        return None
    j = sel[np.lexsort((d[sel], eben[sel]))[0]]
    return mitte[j], float(kanten["knick"][j]), int(flaeche[j]), int(j)


def durchdrungene_flaechen(sp, X, flaechen):
    """Knoten der Nebenseite, die tiefer als `grenze` senkrecht in eine der Hauptflächen `flaechen` eindringen (Lot
    innerhalb der Fläche): dict Fläche → (Zahl der Knoten, größte Tiefe mm)."""
    out = {}
    kn = np.unique(sp.neben_tri)
    for n in flaechen:
        m = sp.haupt_fl == n
        if not m.any():
            continue
        g, innen = wahrer_abstand(X[kn], X, sp.haupt_tri[m], sp.haupt_aussen[m], rand=sp.rand, lot=True)
        tief = innen & (g < -sp.grenze)
        if tief.any():
            out[int(n)] = (int(tief.sum()), float(-g[tief].min()))
    return out


def flaeche_aktiv(ereignisse, i, n, t):
    """Ist Hauptfläche n des Paars i im Zustand zur Zeit t eingeschaltet? ereignisse: [(Zeit, Paar, Fläche, "REMOVE"/"ADD")].
    Ein Ereignis zur Zeit t_e wirkt erst danach (der Zustand bei t_e ist noch mit dem alten Paar gerechnet; PV1: sonst galt die
    Schräge am Schrittende des Ereignisses schon als abgeschaltet und ihr Kontakt als Durchdringung, Doku 33 „PV1“ Nr. 11)."""
    zustand = True
    for t_e, i_e, n_e, art in sorted(ereignisse, key=lambda e: e[0]):
        if i_e == i and n_e == n and t_e < t - 1e-9:
            zustand = art == "ADD"                      # REMOVE und UMKEHREN: Paar Nebenseite → n aus
    return zustand


def naechstes_ereignis(pruefungen, folge, knoten, ereignisse):
    """Kontakt nach wahrem Abstand (PK1, Idee des Nutzers: Kraft nur, wo sich die Flächen berühren): erster
    Ausgabezeitpunkt der Folge `folge` (Programmgrößen mit displacements, nodal_contact_pressure, zeit), an dem die Regel
    verletzt ist –
      (a) Druckknoten tragen mehr als SPALT_ANTEIL der Kraft über einem Spalt in der Verlängerung einer eingeschalteten
          Hauptfläche n (jenseits einer scharfen Kante) → Rollen tauschen: Paar Nebenseite → n aus, Paar n (neben) →
          Nebenseite (haupt) an – die Kante liegt dann auf der Nebenseite (Kante auf Fläche),
      (b) Knoten der Nebenseite dringen tiefer als 0,1·h senkrecht in eine abgeschaltete Hauptfläche n ein → n einschalten.
    pruefungen: SpaltPruefung je Paar; ereignisse wie flaeche_aktiv. Rückgabe: dict(zeit = letzter Ausgabezeitpunkt ohne
    Verstoß (dort greift das Ereignis), zeit_fehler, paar, flaeche, art, anteil bzw. tiefe) oder None."""
    vorher = 0.0
    for pf in sorted(folge, key=lambda f: float(f["zeit"])):
        t = float(pf["zeit"])
        if "nodal_contact_pressure" not in pf:
            vorher = t
            continue
        X = knoten + np.asarray(pf["displacements"], float)
        for sp in pruefungen:
            if sp is None:
                continue
            i = sp.paar.index
            vf = verlaengerte_flaechen(sp, X, pf["nodal_contact_pressure"], u=np.asarray(pf["displacements"], float))
            for n, (anteil, knick) in sorted(vf.items(), key=lambda x: -x[1][0]):
                # PV1: nur Hauptflächen des Paars – für andere Flächen des Hauptbauteils gibt es kein Paar „Nebenseite → n“
                # zum Abschalten; der Rollentausch fügte nur ein umgekehrtes Paar hinzu, und schon dessen Definition
                # verlangsamte P18 auf 30–54 statt 2–13 Iterationen je Inkrement (Doku 33 „PV1“ Nr. 8)
                if (n >= 0 and n in sp.paar.flaechen_haupt and anteil > SPALT_ANTEIL and sp.paar.tausch_erlaubt
                        and flaeche_aktiv(ereignisse, i, n, t)):
                    # immer Rollentausch: auch an flachen Kanten muss die Kante tragen, solange die Gegenseite über sie
                    # rollt – nur abgeschaltet drang die Hakenkante ohne Kraft in die Rundung ein (P18, Doku 33 „PK1“)
                    return dict(zeit=vorher, zeit_fehler=t, paar=i, flaeche=int(n), anteil=float(anteil), knick=knick,
                                art="UMKEHREN")
            aus = [int(n) for n in np.unique(sp.haupt_fl) if not flaeche_aktiv(ereignisse, i, int(n), t)]
            for n, (zahl, tiefe) in durchdrungene_flaechen(sp, X, aus).items():
                return dict(zeit=vorher, zeit_fehler=t, paar=i, flaeche=int(n), art="ADD", knoten=zahl, tiefe=tiefe)
        vorher = t
    return None


def _rollt_nicht(kanten, j, u, knoten, grenze):
    """GW2: Rollt der Kontakt an diesem Nebenknoten NICHT über die Kante j? Relativverschiebung Knoten − Mittel der beiden
    Kantenknoten, in der Tangentialebene (ohne Anteil senkrecht zu den Flächen an der Kante); „rollt“ nur, wenn der Anteil
    QUER zur Kante größer als die Spaltgrenze und mindestens halb so groß wie der Anteil längs ist. Am Gewinde gleitet die
    Mutter ENTLANG der Zahnkante (Schraubenlinie), an der Bohrungskante unter der Mutter wird nur angedrückt – der
    Rollentausch (für Kanten, über die der Kontakt rollt, Schnapphaken) zerstörte dort den Kontakt (Spindel: 0 N statt
    11,8 kN, 1 h; Doku 33 „GW2“)."""
    kk = kanten["knoten"][j]
    rel = np.asarray(u[knoten], float) - 0.5 * (np.asarray(u[kk[0]], float) + np.asarray(u[kk[1]], float))
    e = kanten["e"][j]
    nm = kanten["seiten"][0][0][j] + kanten["seiten"][1][0][j]
    nm = nm / max(float(np.linalg.norm(nm)), 1e-300)
    rel_t = rel - (rel @ nm) * nm
    laengs = abs(float(rel_t @ e))
    quer = float(np.linalg.norm(rel_t - (rel_t @ e) * e))
    return not (quer > float(grenze) and quer >= 0.5 * laengs)


def verlaengerte_flaechen(sp, X, druck, u=None):
    """Für den Kontakt nach wahrem Abstand (PK1): je Programmfläche der Gegenseite der Kraftanteil, den Druckknoten über
    einem Spalt > grenze tragen, weil sie in der Verlängerung dieser Fläche jenseits einer scharfen Kante liegen
    (dict Fläche → (Anteil an der Kontaktkraft, mittlerer Knick der Kante in °); −1 = keiner Kante zuzuordnen)."""
    tri = sp.neben_tri
    pr = np.nan_to_num(np.asarray(druck, float))
    A = 0.5 * np.linalg.norm(np.cross(X[tri[:, 1]] - X[tri[:, 0]], X[tri[:, 2]] - X[tri[:, 0]]), axis=1)
    fla = np.zeros(len(X))
    for j in range(6):
        np.add.at(fla, tri[:, j], A / 6.0)
    kn = np.unique(tri)
    kn = kn[pr[kn] > 0.0]
    if not len(kn):
        return {}
    f = pr[kn] * fla[kn]
    g = wahrer_abstand(X[kn], X, sp.haupt_tri, sp.haupt_aussen, rand=sp.rand)
    ueber = np.nonzero(g > sp.grenze)[0]
    out = {}
    if not len(ueber):
        return out
    kanten = _scharfe_kanten(sp, X)
    F = float(f.sum())
    knick = {}
    for i in ueber:
        ka = _kante_bei(kanten, X[kn[i]], g[i]) if np.isfinite(g[i]) else None
        if ka is not None and u is not None and _rollt_nicht(kanten, ka[3], u, kn[i], sp.grenze):
            continue                    # GW2: kein Rollen über die Kante (Gleiten längs, nur Andrücken)
        n = ka[2] if ka is not None else -1
        out[n] = out.get(n, 0.0) + float(f[i]) / F
        knick[n] = knick.get(n, 0.0) + float(f[i]) / F * (ka[1] if ka is not None else 0.0)
    return {n: (a, knick[n] / a if a > 0 else 0.0) for n, a in out.items()}


# ---------------------------------------------------------------------------------------------- Gegenseite (EX6, N198)
# CalculiX gibt Kontaktdruck, Schub, Status, Spalt und Schlupf nur an den Knoten der NEBENSEITE aus. Die Anzeige zeigte
# deshalb je Stellung nur ein Bauteil mit Kontakt (Schnapphaken: bis zum Rollentausch nur den Block, danach nur den Haken;
# Nutzerbefund N198 „der Schnapper zeigt keinen Kontakt an“). Die Werte werden auf die Oberflächenknoten des Gegenstücks
# übertragen, die höchstens eine halbe Elementkante (des Gegenstücks) von einem ausgewerteten Knoten entfernt liegen
# (verformte Lage): Druck, Schub und Schlupf als größter Wert der Nachbarn, Status als höchster, Spalt als kleinster. Kräfte,
# Ergebnisliste und Bericht bleiben unberührt (sie kommen aus contact_summary bzw. den Nebenknoten). Markierung
# UEBERTRAGEN_FELD = 1 an den übertragenen Knoten – so wird nie zweimal übertragen (Laden älterer Ergebnisse).
UEBERTRAGEN_FELD = "nodal_contact_uebertragen"
GEGENSEITE_RADIUS = 0.5         # Suchradius = 0,5 · mittlere Eckkante der Oberflächendreiecke am Zielknoten
GEGENSEITE_ZUGEWANDT = -0.5     # Normalen von Quelle und Ziel einander zugewandt: n_q · n_z < −0,5 (≥ 120°)


def _oberflaeche_teil(netz, auftrag, teil):
    """Oberflächenknoten eines Bauteils und je Knoten die mittlere Eckkante der anliegenden Dreiecke (unverformt, mm)."""
    _fl, tri, aussen = _gegenseite(netz, auftrag, teil)
    if not len(tri):
        return np.zeros(0, np.int64), np.zeros(0), tri, aussen
    X = np.asarray(netz.knoten, float)
    summe = np.zeros(len(X))
    zahl = np.zeros(len(X))
    for a, b in ((0, 1), (1, 2), (2, 0)):
        L = np.linalg.norm(X[tri[:, a]] - X[tri[:, b]], axis=1)
        for j in range(6):                       # Eck- und Mittelknoten bekommen die Kanten ihres Dreiecks
            np.add.at(summe, tri[:, j], L)
            np.add.at(zahl, tri[:, j], 1.0)
    kn = np.unique(tri)
    return kn, summe[kn] / np.maximum(zahl[kn], 1.0), tri, aussen


def gegenseite_vorbereiten(netz, auftrag):
    """Je mechanischem Kontaktpaar (nicht Verbund) die Oberflächen beider Bauteile: Liste von
    (kn_a, h_a, tri_a, aussen_a, kn_b, h_b, tri_b, aussen_b)."""
    cache, out = {}, []
    for k in getattr(auftrag, "kontakte", ()) or ():
        if k.art == "bonded":
            continue
        for t in (k.bauteil_a, k.bauteil_b):
            if t not in cache:
                cache[t] = _oberflaeche_teil(netz, auftrag, t)
        out.append(cache[k.bauteil_a] + cache[k.bauteil_b])
    return out


def auf_gegenseite(felder, netz, vorb):
    """Kontaktgrößen eines Ausgabezeitpunkts (`felder`, Programmgrößen) auf die Gegenseite übertragen (in place, s. oben).
    `vorb` aus `gegenseite_vorbereiten`. Rückgabe: Zahl der übertragenen Knoten (0, wenn schon übertragen)."""
    from scipy.spatial import cKDTree
    pr = felder.get("nodal_contact_pressure")
    if pr is None or UEBERTRAGEN_FELD in felder or not vorb:
        return 0
    n = len(netz.knoten)
    pr = np.nan_to_num(np.asarray(pr, float)).copy()
    u = felder.get("displacements")
    X = np.asarray(netz.knoten, float) + (np.asarray(u, float) if u is not None else 0.0)
    st = felder.get("nodal_contact_status")
    st = None if st is None else np.asarray(st, float).copy()
    gap = felder.get("nodal_contact_gap")
    gap = None if gap is None else np.asarray(gap, float).copy()
    weitere = {k: np.nan_to_num(np.asarray(felder[k], float)).copy() for k in ("nodal_contact_shear", "nodal_contact_slip")
               if felder.get(k) is not None}
    pr0, st0, gap0 = pr.copy(), None if st is None else st.copy(), None if gap is None else gap.copy()
    w0 = {k: v.copy() for k, v in weitere.items()}
    markiert = np.zeros(n)
    for kn_a, h_a, tri_a, au_a, kn_b, h_b, tri_b, au_b in vorb:
        if not len(kn_a) or not len(kn_b):
            continue
        # Außennormalen in der verformten Lage: übertragen wird nur zwischen einander zugewandten Knoten (sonst färbte sich
        # die Seitenfläche unter einer Kante mit – Bild EX6, Stellung 5)
        N_a, N_b = knoten_normalen(X, tri_a, au_a), knoten_normalen(X, tri_b, au_b)
        for kq, kz, hz, Nq, Nz in ((kn_a, kn_b, h_b, N_a, N_b), (kn_b, kn_a, h_a, N_b, N_a)):
            # Quelle: ausgewertete Knoten (Druck > 0 oder Status/Spalt gesetzt) der einen Seite – Originalwerte
            ausw = pr0[kq] > 0.0
            if st0 is not None:
                ausw |= np.isfinite(st0[kq])
            if gap0 is not None:
                ausw |= np.isfinite(gap0[kq])
            q = kq[ausw]
            # Ziel: Knoten der Gegenseite ohne eigene Auswertung
            frei = pr0[kz] <= 0.0
            if st0 is not None:
                frei &= ~np.isfinite(st0[kz]) | (st0[kz] == 0.0)
            z, r = kz[frei], GEGENSEITE_RADIUS * hz[frei]
            if not len(q) or not len(z):
                continue
            baum = cKDTree(X[q])
            for i, js in enumerate(baum.query_ball_point(X[z], r)):
                if not js:
                    continue
                qi, zi = q[np.asarray(js)], z[i]
                qi = qi[Nq[qi] @ Nz[zi] < GEGENSEITE_ZUGEWANDT]
                if not len(qi):
                    continue
                p_max = float(pr0[qi].max())
                if p_max > pr[zi]:
                    pr[zi] = p_max
                for k, v in weitere.items():
                    v[zi] = max(v[zi], float(w0[k][qi].max()))
                if st is not None:
                    s = st0[qi][np.isfinite(st0[qi])]
                    if len(s):
                        st[zi] = max(float(s.max()), st[zi] if np.isfinite(st[zi]) else -1.0)
                if gap is not None:
                    g = gap0[qi][np.isfinite(gap0[qi])]
                    if len(g):
                        gap[zi] = min(float(g.min()), gap[zi] if np.isfinite(gap[zi]) else np.inf)
                markiert[zi] = 1.0
    felder["nodal_contact_pressure"] = pr
    if st is not None:
        felder["nodal_contact_status"] = st
    if gap is not None:
        felder["nodal_contact_gap"] = gap
    felder.update(weitere)
    felder[UEBERTRAGEN_FELD] = markiert
    return int(markiert.sum())
