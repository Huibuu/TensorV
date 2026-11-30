"""
STL-/OBJ-Import mit Formerkennung (ab v4.2.19, PX3; Entwurf und Messung: Doku 20 § „STL-Import mit Formerkennung“,
Doku 33 § PX2/PX3).

Ein Dreiecksnetz kennt keine Flächen. `stl_to_step(pfad)` erkennt sie (Ebene, Zylinder, Kugel, Kegel, Torus, Rest),
baut daraus einen echten OCCT-Volumenkörper (B-Rep mit Regelflächen) und schreibt ihn als STEP-Datei. Das Programm lädt
danach nur diese STEP-Datei (`importer.load_parts`) – Flächenwahl, `face_hash`, Projekt speichern/laden, Modell-Austausch,
Geometrie anpassen und Submodell laufen unverändert.

Ablauf:
  1. Netz lesen (STL binär/ASCII, OBJ über pv.read), doppelte Punkte zusammenfassen, Umlaufsinn angleichen (außen
     positiv, Hohlräume negativ). Kleine Fehlstellen (≤ 1 % der Diagonale) werden geflickt, sonst werden offene oder
     nicht mannigfaltige Netze abgelehnt.
  2. Formerkennung (`Erkenner`): Keime = ebene Inseln, je Keim Ebene/Zylinder/Kugel/Kegel/Torus anpassen und wachsen
     lassen, größtes Gebiet gewinnt (komplexere Form nur bei > 10 % mehr Fläche); Zusammenfassen gleicher Flächen,
     Freiform-Bruchstücke → Restfläche; übrige Dreiecke → Ebene oder Restfläche.
  3. B-Rep (`baue_koerper`): Grenzen zwischen Gebieten als Ketten von Knoten zu Knoten (Knoten = Netzpunkt mit ≥ 3
     Flächen); jede Kette ist EINE Kante (Gerade bzw. Kreis, wenn alle Punkte ≤ tol darauf liegen, sonst Polygonzug als
     B-Spline Grad 1), gemeinsam für beide Nachbarflächen. Trägerflächen aus den erkannten Parametern, ShapeFix_Face,
     Vernähen, ShapeFix_Shell/Solid, BRepCheck. Restflächen vorerst aus ebenen Dreiecken, danach
     ShapeUpgrade_UnifySameDomain. Ungültiger Körper → facettierter Körper (`importer.mesh_to_solid`) mit Meldung.
"""
import os
import time
import tempfile
import numpy as np

TYPEN = ("PLANE", "CYLINDER", "SPHERE", "CONE", "TORUS")
RANG = {t: i for i, t in enumerate(TYPEN + ("OTHER",))}
TYP_NAMEN = {"PLANE": "Ebene", "CYLINDER": "Zylinder", "SPHERE": "Kugel", "CONE": "Kegel", "TORUS": "Torus",
             "OTHER": "Restfläche"}
ENDUNGEN = (".stl", ".obj")
KLEIN_DREIECKE = 10              # B-STL: Kleingebiet unter so vielen Dreiecken …
KLEIN_ANTEIL = 1e-3              # … oder unter diesem Anteil der Netzfläche (zweiter Durchgang (b), Vorschläge)
TYPWECHSEL_ABW = 0.5             # zweiter Durchgang: Ebene mit anderem Typ nur bis zu dieser Abweichung (tol_d)
FREIFORM_KNICK = 5.0             # Grad: Vorschlag „Freiform“ nur über eine (fast) tangentiale Grenze …
FREIFORM_RMS = 0.05              # … und nur, wenn kein Teil seine eigene Form exakter trifft (RMS in tol_d)
GLATT = 2.0                      # B-STL-2a: Gewicht der Grenzlänge beim Glätten (Grad Normalenwinkel je fremdem Nachbarn)

class ImportAbbruch(Exception):
    """Der Nutzer hat den Import abgebrochen."""


class _Melder:
    """Fortschritt an den Aufrufer: fortschritt(anteil 0…1, text) → False = abbrechen. Höchstens alle 0,2 s."""

    def __init__(self, fortschritt):
        self.f = fortschritt
        self.t = 0.0

    def __call__(self, anteil, text, sofort=False):
        if self.f is None:
            return
        jetzt = time.perf_counter()
        if not sofort and jetzt - self.t < 0.2:
            return
        self.t = jetzt
        if self.f(float(min(max(anteil, 0.0), 1.0)), text) is False:
            raise ImportAbbruch("Import abgebrochen.")


# ----------------------------------------------------------------------------------------------------------------
# Netz
# ----------------------------------------------------------------------------------------------------------------
def lese_netz(pfad):
    """STL (binär/ASCII) oder OBJ → (Punkte (n, 3), Dreiecke (m, 3)). Vielecke werden in Dreiecke zerlegt."""
    import pyvista as pv
    m = pv.read(pfad)
    if not isinstance(m, pv.PolyData):
        m = m.extract_surface()
    m = m.triangulate()
    if m.n_cells == 0:
        raise ValueError("Die Datei enthält keine Dreiecke.")
    F = np.asarray(m.faces, dtype=np.int64).reshape(-1, 4)[:, 1:]
    return np.asarray(m.points, dtype=np.float64), F


def verschmelze(punkte, dreiecke, merge_tol=None, bericht=None):
    """Doppelte Punkte zusammenfassen (STL hat keine Verbindung, jede Ecke steht je Dreieck einzeln in der Datei),
    unbenutzte Punkte und entartete Dreiecke entfernen, kleine Netzfehler flicken (flicke_kleinstfehler;
    Anzahl in bericht["geflickt"]). Rückgabe: (Punkte, Dreiecke)."""
    T = np.asarray(dreiecke, dtype=np.int64).reshape(-1, 3)
    if len(T) == 0:
        raise ValueError("Das Netz enthält keine Dreiecke.")
    benutzt = np.unique(T)
    P = np.asarray(punkte, dtype=np.float64)[benutzt]
    T = np.searchsorted(benutzt, T)
    diag = float(np.linalg.norm(P.max(axis=0) - P.min(axis=0))) or 1.0
    tol = merge_tol if merge_tol is not None else 1e-7 * diag
    key = np.round((P - P.min(axis=0)) / max(tol, 1e-12)).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    T = inv.reshape(-1)[T]
    ok = (T[:, 0] != T[:, 1]) & (T[:, 1] != T[:, 2]) & (T[:, 0] != T[:, 2])
    T = T[ok]
    P = P[first]
    P, T, n = flicke_kleinstfehler(P, T)
    if bericht is not None:
        bericht["geflickt"] = n
    return P, T


def flicke_kleinstfehler(P, T, max_anteil=1e-3, max_ringe=4):
    """
    Kleine Netzfehler schließen, damit ein geschlossener Körper entsteht: Kanten mit 1 oder > 2 Dreiecken (Loch,
    Knäuel aus Splitterdreiecken) samt Dreiecken an ihren Ecken ausschneiden (bei Bedarf weitere Ringe, bis der Rand
    aus einfachen Schleifen besteht) und jede Randschleife mit einem Fächer zum Schleifenmittelpunkt schließen
    (Umlaufsinn wie die Nachbardreiecke). Nur, wenn der ausgeschnittene Bereich ≤ max_anteil der Oberfläche ist und
    die Flicken dieselbe Fläche haben (±2 %; die Fehlstelle kann zwischen langen, dünnen Dreiecken liegen, deshalb
    nicht nach Ausdehnung) – fehlen ganze Flächen, bleibt das Netz offen (Meldung in Netz.pruefe_geschlossen).
    Rückgabe: (P, T, Anzahl Flicken).
    """
    def kanten(T_):
        Eg = np.stack([T_[:, [0, 1]], T_[:, [1, 2]], T_[:, [2, 0]]], axis=1).reshape(-1, 2)
        E = np.sort(Eg, axis=1)
        _, inv, cnt = np.unique(E[:, 0] * (len(P) + 1) + E[:, 1], return_inverse=True, return_counts=True)
        return Eg, E, cnt[inv.reshape(-1)]
    Eg, E, c = kanten(T)
    if (c == 2).all():
        return P, T, 0
    def flaeche(T_, P_=P):
        V = P_[T_]
        return float(0.5 * np.linalg.norm(np.cross(V[:, 1] - V[:, 0], V[:, 2] - V[:, 0]), axis=1).sum())
    # Stufe 1: nur Splitterdreiecke (Fläche ≤ 1e-6 der Oberfläche) an fehlerhaften Kanten entfernen – genügt bei
    # umgeklappten Splittern; geschlossen → fertig
    V = P[T]
    a_t = 0.5 * np.linalg.norm(np.cross(V[:, 1] - V[:, 0], V[:, 2] - V[:, 0]), axis=1)
    an_fehler = np.zeros(len(T), dtype=bool)
    an_fehler[(np.nonzero(c != 2)[0] // 3)] = True
    splitter = an_fehler & (a_t <= 1e-6 * a_t.sum())
    if splitter.any() and (kanten(T[~splitter])[2] == 2).all():
        return P, T[~splitter], 1
    weg = np.zeros(len(T), dtype=bool)
    ecken = np.unique(E[c != 2])
    for _ in range(max_ringe):
        weg |= np.isin(T, ecken).any(axis=1)
        Eg2, E2, c2 = kanten(T[~weg])
        if (c2 > 2).any():
            ecken = np.unique(np.r_[ecken, E2[c2 > 2].ravel()])
            continue
        rand = Eg2[c2 == 1]                                 # gerichtete Randkanten der verbleibenden Dreiecke
        if len(rand) == 0:
            break
        aus = np.bincount(rand[:, 0], minlength=len(P))
        if (aus[aus > 0] == 1).all():                       # jede Randecke genau einmal → einfache Schleifen
            break
        ecken = np.unique(np.r_[ecken, rand[aus[rand[:, 0]] > 1].ravel()])
    else:
        return P, T, 0
    T2 = T[~weg]
    rand = kanten(T2)[0][kanten(T2)[2] == 1]
    nach = {int(u): int(v) for u, v in rand}
    neu_p, neu_t, n = [], [], 0
    besucht = set()
    for start in list(nach):
        if start in besucht:
            continue
        schl = [start]
        besucht.add(start)
        v = nach[start]
        while v != start and v in nach and v not in besucht:
            schl.append(v)
            besucht.add(v)
            v = nach[v]
        if v != start:
            return P, T, 0                                  # kein geschlossener Rand
        Q = P[schl]
        m_idx = len(P) + len(neu_p)
        neu_p.append(Q.mean(axis=0))
        for i in range(len(schl)):                          # Randkante u→v gehört dem Nachbarn → Flicken v→u
            neu_t.append([schl[(i + 1) % len(schl)], schl[i], m_idx])
        n += 1
    if not neu_t:
        return P, T, 0
    P2 = np.vstack([P, np.array(neu_p)])
    T3 = np.array(neu_t, dtype=np.int64)
    a_weg, a_neu = flaeche(T[weg]), flaeche(T3, P2)
    if a_weg > max_anteil * flaeche(T) or abs(a_neu - a_weg) > 0.02 * a_weg + 1e-12:
        return P, T, 0                                      # zu groß oder Flicken passt nicht zur Fehlstelle
    return P2, np.vstack([T2, T3]), n


def zerlege_koerper(P, T):
    """
    Netz (Punkte schon zusammengefasst) → Liste von Dreiecksindizes je Körper. Berührende Körper (Baugruppe in einer
    Datei) teilen Kanten mit 4, 6 … Dreiecken: um jede solche Kante werden die Dreiecke nach dem Winkel sortiert und so
    gepaart, dass dazwischen Material liegt (Dreieck mit Kante v→u öffnet einen Keil in Drehrichtung, das nächste mit
    u→v schließt ihn). Zusammenhangskomponenten über die gepaarten Kanten sind die Schalen; Schalen, die in einer
    anderen liegen (Windungszahl), sind Hohlräume und gehören zum umgebenden Körper. Reihenfolge wie in der Datei.
    """
    m = len(T)
    paare = _keilpaare(P, T)
    lab = _komponenten(m, paare)
    gruppen = list(_gruppen(lab).values())
    gruppen.sort(key=lambda g: int(g.min()))
    if len(gruppen) == 1:
        return gruppen
    V = P[T]
    tiefe, eltern = [], []
    for i, g in enumerate(gruppen):
        drin = [j for j, h in enumerate(gruppen) if j != i and _schale_in_schale(V[g], V[h], 0.75)]
        tiefe.append(len(drin))
        eltern.append(drin)
    koerper = {}
    for i, g in enumerate(gruppen):
        if tiefe[i] % 2 == 0:
            koerper.setdefault(i, []).append(g)
        else:                                               # Hohlraum: zum innersten umgebenden Körper
            j = max(eltern[i], key=lambda k: tiefe[k])
            koerper.setdefault(j, []).append(g)
    return [np.concatenate(koerper[i]) for i in sorted(koerper)]


def _keilpaare(P, T):
    """Paare von Dreiecken, zwischen denen über eine gemeinsame Kante Material liegt: bei 2 Dreiecken je Kante diese,
    bei 4, 6 … je Materialkeil (Dreiecke um die Kante nach dem Winkel sortiert, s. zerlege_koerper)."""
    m = len(T)
    Eg = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], axis=1).reshape(-1, 2)
    E = np.sort(Eg, axis=1)
    tri = np.repeat(np.arange(m), 3)
    gegenueber = T[tri, (np.tile([2, 0, 1], m))]            # dritte Ecke des Dreiecks zur Kante
    key = E[:, 0] * (len(P) + 1) + E[:, 1]
    order = np.argsort(key, kind="stable")
    ks = key[order]
    start = np.r_[0, np.nonzero(np.diff(ks))[0] + 1]
    cnt = np.diff(np.r_[start, len(ks)])
    two = start[cnt == 2]
    paare = [np.stack([tri[order][two], tri[order][two + 1]], axis=1)]
    for s, c in zip(start[cnt > 2], cnt[cnt > 2]):
        if c % 2:
            continue                                        # ungerade Zahl: bleibt offen → Meldung später
        idx = order[s:s + c]
        u, v = E[idx[0]]
        e = _einheit(P[v] - P[u])
        x, y = _basis(e)
        w = P[gegenueber[idx]] - P[u]
        th = np.arctan2(w @ y, w @ x)
        # Winkelsprung (±π) in die größte Lücke zwischen den Flächen legen, sonst zerreißt er deckungsgleiche Paare
        ts = np.sort(th)
        luecke = np.diff(np.r_[ts, ts[0] + 2 * np.pi])
        k_ = int(np.argmax(luecke))
        th = np.mod(th - (ts[k_] + 0.5 * luecke[k_]), 2 * np.pi)
        auf = Eg[idx, 0] == u                               # Dreieck läuft u→v
        # deckungsgleiche Flächen zweier Körper (gleicher Winkel): erst schließt der eine Keil, dann öffnet der nächste
        o = np.argsort(th + np.where(auf, -1e-6, 1e-6))
        idx, auf = idx[o], auf[o]
        # Keil beginnt bei einem Dreieck v→u (Material in Drehrichtung) und endet beim nächsten u→v
        for i in range(c):
            if not auf[i] and auf[(i + 1) % c]:
                paare.append(np.array([[tri[idx[i]], tri[idx[(i + 1) % c]]]]))
    return np.concatenate(paare) if paare else np.zeros((0, 2), dtype=np.int64)


class Netz:
    """Dreiecksnetz mit zusammengefassten Punkten, Normalen, Flächen und Nachbarschaft über gemeinsame Kanten."""

    def __init__(self, punkte, dreiecke, merge_tol=None):
        self.P, self.T = verschmelze(punkte, dreiecke, merge_tol)
        self.diag = float(np.linalg.norm(self.P.max(axis=0) - self.P.min(axis=0))) or 1.0
        self._aufbau()

    def _aufbau(self):
        V = self.P[self.T]
        cr = np.cross(V[:, 1] - V[:, 0], V[:, 2] - V[:, 0])
        a2 = np.linalg.norm(cr, axis=1)
        self.A = 0.5 * a2
        self.N = cr / np.maximum(a2, 1e-300)[:, None]
        self.C = V.mean(axis=1)
        self._nachbarn()

    def _nachbarn(self):
        m = len(self.T)
        Eg = np.stack([self.T[:, [0, 1]], self.T[:, [1, 2]], self.T[:, [2, 0]]], axis=1).reshape(-1, 2)
        vor = Eg[:, 0] < Eg[:, 1]                          # Umlaufrichtung der Kante im Dreieck
        E = np.sort(Eg, axis=1)
        tri = np.repeat(np.arange(m), 3)
        key = E[:, 0] * (len(self.P) + 1) + E[:, 1]
        order = np.argsort(key, kind="stable")
        ks, ts = key[order], tri[order]
        start = np.r_[0, np.nonzero(np.diff(ks))[0] + 1]
        cnt = np.diff(np.r_[start, len(ks)])
        two = start[cnt == 2]                              # mannigfaltige Kanten
        a, b = ts[two], ts[two + 1]
        self.kanten_paare = np.stack([a, b], axis=1)
        self.kanten_vert = E[order][two]
        # gleichsinnig umlaufende Nachbarn (beide Dreiecke laufen die Kante in derselben Richtung) → Umlaufsinn falsch
        self.kanten_gegensinnig = vor[order][two] != vor[order][two + 1]
        cosw = np.clip(np.einsum("ij,ij->i", self.N[a], self.N[b]), -1.0, 1.0)
        self.knick = np.degrees(np.arccos(cosw))
        rows = np.r_[a, b]
        cols = np.r_[b, a]
        w = np.r_[self.knick, self.knick]
        o = np.argsort(rows, kind="stable")
        self.nb_idx = cols[o]
        self.nb_knick = w[o]
        self.nb_ptr = np.r_[0, np.cumsum(np.bincount(rows, minlength=m))]
        self.n_rand = int((cnt == 1).sum())
        self.n_nonmanifold = int((cnt > 2).sum())

    def nachbarn_von(self, tris, max_knick=None):
        tris = np.asarray(tris, dtype=np.int64)
        s, e = self.nb_ptr[tris], self.nb_ptr[tris + 1]
        ln = e - s
        if ln.sum() == 0:
            return np.zeros(0, dtype=np.int64)
        idx = np.repeat(s - np.r_[0, np.cumsum(ln)[:-1]], ln) + np.arange(ln.sum())
        nb = self.nb_idx[idx]
        if max_knick is not None:
            nb = nb[self.nb_knick[idx] < max_knick]
        return np.unique(nb)

    def pruefe_geschlossen(self):
        """Offene oder nicht mannigfaltige Netze ergeben keinen Volumenkörper → ValueError mit den Zahlen."""
        if self.n_rand or self.n_nonmanifold:
            teile = []
            if self.n_rand:
                teile.append(f"{self.n_rand} freie Kanten (Netz offen)")
            if self.n_nonmanifold:
                teile.append(f"{self.n_nonmanifold} Kanten mit mehr als zwei Dreiecken (nicht mannigfaltig)")
            raise ValueError("Das Netz ist kein geschlossener Körper: " + ", ".join(teile) + ".\n"
                             "Bitte das Netz vorher schließen/reparieren.")

    def orientiere(self):
        """Umlaufsinn angleichen: je Zusammenhangskomponente einheitlich, außen positiv, Hohlräume (in einer anderen
        Komponente liegend) negativ. Rückgabe: Anzahl umgedrehter Dreiecke."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import breadth_first_order, connected_components
        m = len(self.T)
        kp = self.kanten_paare
        flip = np.zeros(m, dtype=bool)
        if len(kp) and not self.kanten_gegensinnig.all():
            # Paritätsübertragung über einen Breitensuchbaum je Komponente
            w = np.where(self.kanten_gegensinnig, 1, 2)
            g = coo_matrix((np.r_[w, w], (np.r_[kp[:, 0], kp[:, 1]], np.r_[kp[:, 1], kp[:, 0]])), shape=(m, m)).tocsr()
            _, comp = connected_components(g, directed=False)
            besucht = np.zeros(m, dtype=bool)
            for c0 in np.unique(comp):
                s = int(np.nonzero(comp == c0)[0][0])
                order, pred = breadth_first_order(g, s, directed=False, return_predecessors=True)
                besucht[order] = True
                for t in order[1:]:
                    p = pred[t]
                    flip[t] = flip[p] ^ (g[p, t] == 2)
        n_flip = int(flip.sum())
        if n_flip:
            self.T[flip] = self.T[flip][:, ::-1]
        # Vorzeichen je Komponente (Volumen, Verschachtelung)
        lab = _komponenten(m, kp)
        gruppen = _gruppen(lab)
        V = self.P[self.T]
        vol_t = np.einsum("ij,ij->i", V[:, 0], np.cross(V[:, 1], V[:, 2])) / 6.0
        dreh = np.zeros(m, dtype=bool)
        kompos = list(gruppen.values())
        for i, tris in enumerate(kompos):
            vol = float(vol_t[tris].sum())
            tiefe = 0
            if len(kompos) > 1:
                for j, tj in enumerate(kompos):
                    if j != i and _schale_in_schale(V[tris], V[tj], 0.5):
                        tiefe += 1
            soll_positiv = tiefe % 2 == 0
            if (vol > 0) != soll_positiv:
                dreh[tris] = True
        if dreh.any():
            self.T[dreh] = self.T[dreh][:, ::-1]
            n_flip += int(dreh.sum())
        if n_flip:
            self._aufbau()
        return n_flip

    def volumen(self):
        V = self.P[self.T]
        return float(np.einsum("ij,ij->i", V[:, 0], np.cross(V[:, 1], V[:, 2])).sum() / 6.0)


def _schale_in_schale(Vi, Vj, schwelle, max_proben=24):
    """True, wenn die Schale i (Dreiecke Vi) ganz im Inneren der Schale j (Dreiecke Vj) liegt: alle Stichproben – Schwerpunkte
    von bis zu `max_proben` gleichmäßig verteilten Dreiecken – haben |Windungszahl| > schwelle. Ein einzelner Punkt genügt
    nicht: Bei Übermaß (Presssitz, O-Ring in der Nut) liegt nur ein Teil der Oberfläche im anderen Körper, die übrigen
    Flächen (Stirnseiten) nicht – solche Körper sind keine Hohlräume voneinander."""
    idx = np.unique(np.linspace(0, len(Vi) - 1, min(len(Vi), max_proben)).astype(int))
    return all(abs(_windungszahl(Vi[k].mean(axis=0), Vj)) > schwelle for k in idx)


def _windungszahl(p, V):
    """Verallgemeinerte Windungszahl des Punkts p bezüglich der Dreiecke V (k, 3, 3): ≈ ±1 innen, 0 außen."""
    a, b, c = V[:, 0] - p, V[:, 1] - p, V[:, 2] - p
    la, lb, lc = (np.linalg.norm(x, axis=1) for x in (a, b, c))
    zaehler = np.einsum("ij,ij->i", a, np.cross(b, c))
    nenner = (la * lb * lc + np.einsum("ij,ij->i", a, b) * lc + np.einsum("ij,ij->i", a, c) * lb
              + np.einsum("ij,ij->i", b, c) * la)
    return float(2.0 * np.arctan2(zaehler, nenner).sum() / (4.0 * np.pi))


def rauschschaetzung(netz):
    """
    Rauschen σ der Ecken: Abstand der Gegenecke des Nachbardreiecks von der Ebene des Dreiecks über Kanten mit
    Knick < 10°, 25-%-Quantil / 0,45 (bei Gaußrauschen ist das 25-%-Quantil dieses Abstands ≈ 0,45 σ).
    CAD-Netze: Ebenen liefern exakt 0 → σ ≈ 0; Anteil exakt ebener Kantenpaare in netz.anteil_exakt.
    """
    kp = netz.kanten_paare[netz.knick < 10.0]
    netz.anteil_exakt = 0.0
    if len(kp) == 0:
        return 0.0
    a, b = kp[:, 0], kp[:, 1]
    Tb = netz.T[b]
    ina = (Tb[:, :, None] == netz.T[a][:, None, :]).any(axis=2)
    gegen = Tb[np.arange(len(b)), np.argmin(ina, axis=1)]
    d = np.abs(np.einsum("ij,ij->i", netz.N[a], netz.P[gegen] - netz.P[netz.T[a][:, 0]]))
    netz.anteil_exakt = float(np.mean(d < 1e-6 * netz.diag))
    return float(np.quantile(d, 0.25) / 0.45)


# ----------------------------------------------------------------------------------------------------------------
# Formen: Abstand, Normale, Anpassung
# ----------------------------------------------------------------------------------------------------------------
def _einheit(v):
    v = np.asarray(v, dtype=np.float64)
    return v / max(np.linalg.norm(v), 1e-300)


def _basis(a):
    a = _einheit(a)
    h = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
    u = _einheit(np.cross(a, h))
    return u, np.cross(a, u)


def _kreis2d(x, y):
    M = np.stack([x, y, np.ones_like(x)], axis=1)
    sol, *_ = np.linalg.lstsq(M, -(x * x + y * y), rcond=None)
    cx, cy = -sol[0] / 2, -sol[1] / 2
    r2 = cx * cx + cy * cy - sol[2]
    return cx, cy, float(np.sqrt(max(r2, 0.0)))


def _achse_aus_winkeln(th, ph):
    return np.array([np.sin(th) * np.cos(ph), np.sin(th) * np.sin(ph), np.cos(th)])


def _winkel_aus_achse(a):
    a = _einheit(a)
    return float(np.arccos(np.clip(a[2], -1, 1))), float(np.arctan2(a[1], a[0]))


def _kerne():
    """Warp-Kernel des Erkenners (stl_gpu) – je Prozess einmal angelegt: Ausgleich und Torus-Startwert."""
    if _KERNE.get("lm") is None:
        from . import stl_gpu
        if not stl_gpu.verfuegbar():
            raise RuntimeError("STL-Import: Warp ist nicht verfügbar (Formerkennung braucht die Warp-Kernel).")
        _KERNE["lm"], _KERNE["seele"] = stl_gpu.Ausgleich(), stl_gpu.Seele()
    return _KERNE


_KERNE = {}


def _ausgleich(typ, pts, x0, max_nfev, hu=None, hv=None):
    """Kleinste Quadrate (Levenberg-Marquardt) über die Abstände der Punkte von der Form. Z9: MINPACK über scipy mit
    analytischer Jacobi-Matrix; Z10: dieselbe MINPACK-Routine (lmder) als Warp-Kernel (`stl_gpu.Ausgleich`) – je
    Iteration kein Python-Aufruf mehr (scipy kostete ~55 µs je Iteration, 98 % der Ausgleiche haben < 100 Punkte),
    gleiche Iterationszahl wie scipy in 4 967 von 4 978 Fällen, Parameter bis auf Rundung gleich (Doku 33 § Z10).
    Residuen und Jacobi-Matrizen der Formen stehen im Kernel. Weniger Punkte als Parameter: Fehler, `_ausgleichen`
    behält dann die Form."""
    if len(pts) < len(x0):
        raise ValueError("weniger Punkte als Parameter")
    return _kerne()["lm"].loese(typ, pts, np.asarray(x0, dtype=np.float64), max_nfev, hu, hv)[0]


class Ebene:
    typ = "PLANE"

    def __init__(self, n, d):
        self.n, self.d = _einheit(n), float(d)

    def abstand(self, p):
        return np.abs(p @ self.n - self.d)

    def normale(self, p):
        return np.broadcast_to(self.n, p.shape)

    @staticmethod
    def passe(pts, nrm, w):
        c = pts.mean(axis=0)
        _, _, Vt = np.linalg.svd(pts - c, full_matrices=False)
        n = Vt[2]
        if n @ (w[:, None] * nrm).sum(axis=0) < 0:
            n = -n
        return Ebene(n, n @ c)

    def param(self):
        return {"normale": self.n.tolist(), "d": self.d}


class Zylinder:
    typ = "CYLINDER"

    def __init__(self, a, x0, r):
        self.a, self.x0, self.r = _einheit(a), np.asarray(x0, float), float(r)

    def _rad(self, p):
        q = p - self.x0
        return q - np.outer(q @ self.a, self.a)

    def abstand(self, p):
        return np.abs(np.linalg.norm(self._rad(p), axis=1) - self.r)

    def normale(self, p):
        q = self._rad(p)
        return q / np.maximum(np.linalg.norm(q, axis=1), 1e-300)[:, None]

    @staticmethod
    def passe(pts, nrm, w, min_spanne=0.0016):
        M = (w[:, None, None] * nrm[:, :, None] * nrm[:, None, :]).sum(axis=0)
        ev, V = np.linalg.eigh(M)
        if ev[1] < min_spanne * ev[2]:
            return None                                    # Normalen kaum gespreizt → keine Achse
        a = V[:, 0]
        u, v = _basis(a)
        cx, cy, r = _kreis2d(pts @ u, pts @ v)
        return Zylinder(a, cx * u + cy * v, r)

    def verfeinere(self, pts, max_nfev=300):
        """Parameter θ, φ (Achse), Achspunkt in der Normalebene (u, v) und r."""
        u, v = _basis(self.a)
        th, ph = _winkel_aus_achse(self.a)
        x0 = self.x0 - (self.x0 @ self.a) * self.a
        x = _ausgleich("CYLINDER", pts, [th, ph, x0 @ u, x0 @ v, self.r], max_nfev, u, v)
        return Zylinder(_achse_aus_winkeln(x[0], x[1]), x[2] * u + x[3] * v, abs(x[4]))

    def param(self):
        return {"achse": self.a.tolist(), "punkt": self.x0.tolist(), "radius": self.r}


class Kugel:
    typ = "SPHERE"

    def __init__(self, c, r):
        self.c, self.r = np.asarray(c, float), float(r)

    def abstand(self, p):
        return np.abs(np.linalg.norm(p - self.c, axis=1) - self.r)

    def normale(self, p):
        q = p - self.c
        return q / np.maximum(np.linalg.norm(q, axis=1), 1e-300)[:, None]

    @staticmethod
    def passe(pts, nrm, w, min_spanne=0.0016):
        M = (w[:, None, None] * nrm[:, :, None] * nrm[:, None, :]).sum(axis=0)
        ev = np.linalg.eigvalsh(M)
        if ev[0] < min_spanne * ev[2]:
            return None                                    # Normalen nicht in zwei Richtungen gespreizt
        A = np.c_[2 * pts, np.ones(len(pts))]
        sol, *_ = np.linalg.lstsq(A, (pts * pts).sum(axis=1), rcond=None)
        c = sol[:3]
        return Kugel(c, np.sqrt(max(sol[3] + c @ c, 0.0)))

    def verfeinere(self, pts, max_nfev=300):
        x = _ausgleich("SPHERE", pts, np.r_[self.c, self.r], max_nfev)
        return Kugel(x[:3], abs(x[3]))

    def param(self):
        return {"mitte": self.c.tolist(), "radius": self.r}


class Kegel:
    typ = "CONE"

    def __init__(self, s, a, phi):
        self.s, self.a, self.phi = np.asarray(s, float), _einheit(a), float(phi)   # Spitze, Achse, halber Öffnungswinkel

    def _hr(self, p):
        v = p - self.s
        h = v @ self.a
        rv = v - np.outer(h, self.a)
        return h, rv

    def abstand(self, p):
        h, rv = self._hr(p)
        r = np.linalg.norm(rv, axis=1)
        return np.abs(r * np.cos(self.phi) - h * np.sin(self.phi))

    def normale(self, p):
        h, rv = self._hr(p)
        er = rv / np.maximum(np.linalg.norm(rv, axis=1), 1e-300)[:, None]
        return np.cos(self.phi) * er - np.sin(self.phi) * self.a

    @staticmethod
    def passe(pts, nrm, w, ctr, min_sin=np.sin(np.radians(1.0))):
        wn = w / w.sum()
        nm = (wn[:, None] * nrm).sum(axis=0)
        D = nrm - nm
        M = (wn[:, None, None] * D[:, :, None] * D[:, None, :]).sum(axis=0)
        ev, V = np.linalg.eigh(M)
        if ev[1] < 1e-4 * max(ev[2], 1e-300):
            return None
        a = V[:, 0]
        c = float(nrm @ a @ wn)
        if abs(c) < min_sin:
            return None                                    # praktisch ein Zylinder
        # Spitze: alle Tangentialebenen gehen durch sie
        K = (w[:, None, None] * nrm[:, :, None] * nrm[:, None, :]).sum(axis=0)
        rhs = (w[:, None] * nrm * np.einsum("ij,ij->i", nrm, ctr)[:, None]).sum(axis=0)
        try:
            s = np.linalg.solve(K, rhs)
        except np.linalg.LinAlgError:
            return None
        h = (pts - s) @ a
        if np.median(h) < 0:
            a = -a
            h = -h
        r = np.linalg.norm((pts - s) - np.outer(h, a), axis=1)
        ok = h > 1e-12
        if ok.sum() < 3:
            return None
        phi = float(np.arctan(np.median(r[ok] / h[ok])))
        return Kegel(s, a, phi)

    def verfeinere(self, pts, max_nfev=300):
        """Parameter Spitze, θ, φ (Achse), halber Öffnungswinkel."""
        th, ph = _winkel_aus_achse(self.a)
        x = _ausgleich("CONE", pts, np.r_[self.s, th, ph, self.phi], max_nfev)
        return Kegel(x[:3], _achse_aus_winkeln(x[3], x[4]), x[5])

    def param(self):
        return {"spitze": self.s.tolist(), "achse": self.a.tolist(), "halbwinkel_grad": float(np.degrees(self.phi))}


class Torus:
    typ = "TORUS"

    def __init__(self, c, a, R, r):
        self.c, self.a, self.R, self.r = np.asarray(c, float), _einheit(a), float(R), float(r)

    def _geo(self, p):
        q = p - self.c
        h = q @ self.a
        rv = q - np.outer(h, self.a)
        rho = np.linalg.norm(rv, axis=1)
        return h, rv, rho

    def abstand(self, p):
        h, rv, rho = self._geo(p)
        return np.abs(np.sqrt((rho - self.R) ** 2 + h * h) - self.r)

    def normale(self, p):
        h, rv, rho = self._geo(p)
        e = rv / np.maximum(rho, 1e-300)[:, None]
        q = p - (self.c + self.R * e)
        return q / np.maximum(np.linalg.norm(q, axis=1), 1e-300)[:, None]

    @staticmethod
    def passe(pts, nrm, w, ctr, diag):
        """Startwert: für 80 Probe-Nebenradien r liegen die Punkte S = C − r·N beim Torus auf dem Seelenkreis → Ebene
        und Kreis, kleinster Rest gewinnt, danach feiner um das beste r (Warp-Kernel `stl_gpu.Seele`, ein Faden je r;
        Z10: vorher SVD je r in numpy, 6,9× langsamer, gleiche Wahl in 600/600 Fällen)."""
        g = np.geomspace(1e-3 * diag, 0.5 * diag, 40)
        rs = np.r_[g, -g]
        seele = _kerne()["seele"].rechne
        res, c, a, R = seele(ctr, nrm, rs)
        k = int(np.argmin(res))
        rs2 = rs[k] * np.geomspace(0.85, 1.18, 21)                         # feiner um das beste r
        res2, c2, a2, R2 = seele(ctr, nrm, rs2)
        k2 = int(np.argmin(res2))
        r, c, a, R = rs2[k2], c2[k2], a2[k2], R2[k2]
        if not np.isfinite(R) or R > 50 * diag:
            return None
        return Torus(c, a, R, abs(r))

    def verfeinere(self, pts, max_nfev=300):
        """Parameter Mitte, θ, φ (Achse), R, r."""
        th, ph = _winkel_aus_achse(self.a)
        x = _ausgleich("TORUS", pts, np.r_[self.c, th, ph, self.R, self.r], max_nfev)
        return Torus(x[:3], _achse_aus_winkeln(x[3], x[4]), abs(x[5]), abs(x[6]))

    def param(self):
        return {"mitte": self.c.tolist(), "achse": self.a.tolist(), "R": self.R, "r": self.r}


# ----------------------------------------------------------------------------------------------------------------
# Viele Formen eines Typs zugleich bewerten (Z10): Parameter je Form als Zeile einer Matrix
#   PLANE [n, d] · CYLINDER [x0, a, r] · SPHERE [c, r] · CONE [s, a, φ] · TORUS [c, a, R, r]
# ----------------------------------------------------------------------------------------------------------------
def _form_aus_zeile(typ, z):
    if typ == "PLANE":
        return Ebene(z[:3], z[3])
    if typ == "CYLINDER":
        return Zylinder(z[3:6], z[:3], z[6])
    if typ == "SPHERE":
        return Kugel(z[:3], z[3])
    if typ == "CONE":
        return Kegel(z[:3], z[3:6], z[6])
    return Torus(z[:3], z[3:6], z[6], z[7])


def _zeile(form):
    """Form → Parameterzeile (Umkehrung von `_form_aus_zeile`)."""
    if form.typ == "PLANE":
        return np.r_[form.n, form.d]
    if form.typ == "CYLINDER":
        return np.r_[form.x0, form.a, form.r]
    if form.typ == "SPHERE":
        return np.r_[form.c, form.r]
    if form.typ == "CONE":
        return np.r_[form.s, form.a, form.phi]
    return np.r_[form.c, form.a, form.R, form.r]


def _lstsq_stapel(M, b):
    """Kleinste Quadrate für einen Stapel kleiner Systeme M (K, m, p) x = b (K, m) über die Pseudoinverse (SVD, wie
    np.linalg.lstsq mit rcond = eps·max(m, p)); Zeilen mit lauter Nullen zählen nicht."""
    rc = np.finfo(np.float64).eps * max(M.shape[1], M.shape[2])
    return np.einsum("kpm,km->kp", np.linalg.pinv(M, rcond=rc), b)


# ----------------------------------------------------------------------------------------------------------------
# Wachsen und Erkennen
# ----------------------------------------------------------------------------------------------------------------
class Erkenner:
    """
    Formerkennung auf einem geschlossenen Netz. Toleranzen aus dem Netz: Abstand tol_d = max(2e-5·Diagonale, 4σ);
    CAD-Netze (≥ 25 % der flachen Kantenpaare exakt eben) σ aus Kantenpaaren, sonst aus den größten Ebenen
    (Toleranzleiter 1e-5/1e-4/1e-3 · Diagonale). Normalenwinkel α = 15° plus Rauschzuschlag je Dreieck.
    """

    def __init__(self, netz, tol_d=None, alpha_grad=15.0, melder=None):
        self.n = netz
        self.melder = melder
        self.alpha_grad = alpha_grad
        self.frei = np.ones(len(netz.T), dtype=bool)
        self.versucht = np.zeros(len(netz.T), dtype=bool)
        self.label = -np.ones(len(netz.T), dtype=np.int64)
        self.gebiete = []
        self.bew = None                       # Warp-Bewerter (stl_gpu), beim ersten Gebrauch angelegt
        self.a_belegt = 0.0                   # Fläche der übernommenen Dreiecke (Fortschritt ohne Summe über das Netz)
        self.sigma = rauschschaetzung(netz)
        s_e = self._sigma_aus_ebenen() if netz.anteil_exakt < 0.25 else None
        if s_e is not None:
            self.sigma = s_e
        self._setze_toleranz(tol_d if tol_d is not None else max(2e-5 * netz.diag, 4.0 * self.sigma))

    def _setze_toleranz(self, tol_d):
        """Abstandstoleranz und Normalentoleranz je Dreieck: Rauschen σ kippt die Normale kleiner Dreiecke um
        ≈ atan(σ / Höhe) – bei verrauschten, fein vernetzten Radien sonst kein einziges Dreieck innerhalb α."""
        netz = self.n
        self.tol_d = float(tol_d)
        L = np.linalg.norm(netz.P[netz.T[:, [1, 2, 0]]] - netz.P[netz.T], axis=2).max(axis=1)
        h = 2.0 * netz.A / np.maximum(L, 1e-300)
        zus = np.degrees(np.arctan(3.0 * self.sigma / np.maximum(h, 1e-300)))
        self.cos_t = np.cos(np.radians(np.minimum(self.alpha_grad + zus, 60.0)))
        if self.bew is not None:
            self.bew.set_cos(self.cos_t)

    def _helfer_holen(self):
        """Helferprozesse (Z10) für große Netze, beim ersten Bedarf gestartet; None bei kleinen Netzen."""
        if getattr(self, "_helfer", None) is None:
            self._helfer = False
            if len(self.n.T) >= _HELFER_AB_DREIECKE and _helfer_anzahl() >= 2:
                try:
                    self._helfer = _Helfer(self, _helfer_anzahl())
                except Exception:  # noqa: BLE001 – ohne Helfer rechnet der Erkenner allein (gleiches Ergebnis)
                    self._helfer = False
        return self._helfer or None

    def _helfer_schliessen(self):
        h = getattr(self, "_helfer", None)
        if h:
            h.schliesse(self)
        self._helfer = None

    def _bewerter(self):
        """Warp-Bewerter (stl_gpu.Bewerter): Netz einmal als Warp-Felder, `frei` geteilt."""
        if self.bew is None:
            from . import stl_gpu
            _kerne()                                              # prüft Warp, legt Ausgleich/Torus-Startwert an
            cos_t = getattr(self, "cos_t", None)                # vor der ersten Toleranz (Rauschschätzung): Platzhalter
            self.bew = stl_gpu.Bewerter(self.n, self.frei, np.ones(len(self.n.T)) if cos_t is None else cos_t)
        return self.bew

    def _sigma_aus_ebenen(self, n_keime=10):
        """Rauschen aus den größten ebenen Gebieten (Toleranzleiter 1e-5/1e-4/1e-3 · Diagonale, die kleinste Stufe mit
        ≥ 30 Ecken zählt; 1,4826 · MAD um die ausgeglichene Ebene; Median über die Keime). None ohne solche Ebene."""
        n = self.n
        werte = []
        for seed in np.argsort(-n.A)[:n_keime]:
            umgs = self.umgebungen(np.array([seed]))
            if not umgs:
                continue
            for stufe in (1e-5, 1e-4, 1e-3):
                self._setze_toleranz(max(stufe * n.diag, 4.0 * self.sigma))
                self.cos_t[:] = np.cos(np.radians(45.0))   # Normalen großzügig (kleine Dreiecke kippen)
                f = self._passe("PLANE", umgs[0])
                if f is None:
                    break
                reg = self.wachse(f, [int(seed)])
                vid = np.unique(n.T[reg]) if len(reg) else np.zeros(0, dtype=np.int64)
                if len(vid) >= 30:
                    f = Ebene.passe(n.P[vid], n.N[reg], n.A[reg])
                    d = n.P[vid] @ f.n - f.d
                    werte.append(1.4826 * float(np.median(np.abs(d - np.median(d)))))
                    break
        return float(np.median(werte)) if werte else None

    def passt(self, form, tris, faktor=1.0):
        if len(tris) >= 64:                                  # Z10: große Mengen im Kernel, kleine mit numpy
            return self.bew.passt_stapel(form.typ, _zeile(form)[None], tris, faktor * self.tol_d)[0]
        V = self.n.P[self.n.T[tris]].reshape(-1, 3)
        d = form.abstand(V).reshape(-1, 3).max(axis=1)
        ok = d <= faktor * self.tol_d
        if ok.any():
            t = tris[ok]
            cn = np.abs(np.einsum("ij,ij->i", self.n.N[t], form.normale(self.n.C[t])))
            ok[np.nonzero(ok)[0][cn < self.cos_t[t]]] = False
        return ok

    def wachse(self, form, keim):
        """Gebiet des Keims: Zusammenhangskomponente der freien Dreiecke, die die Form trägt (Breitensuche über die
        Kantennachbarschaft, jedes Dreieck einmal geprüft). Z10: Warp-Kernel auf der CPU, 22× schneller als die
        Breitensuche mit numpy, gleiche Gebiete."""
        return self._bewerter().wachse(form.typ, _zeile(form), keim, self.tol_d)

    def _daten(self, tris):
        vid = np.unique(self.n.T[tris])
        return self.n.P[vid], self.n.N[tris], self.n.A[tris], self.n.C[tris]

    def _passe(self, typ, tris):
        pts, nrm, w, ctr = self._daten(tris)
        if len(pts) < 4:
            return None
        if typ == "PLANE":
            return Ebene.passe(pts, nrm, w)
        if typ == "CYLINDER":
            return Zylinder.passe(pts, nrm, w)
        if typ == "SPHERE":
            return Kugel.passe(pts, nrm, w)
        if typ == "CONE":
            return Kegel.passe(pts, nrm, w, ctr)
        return Torus.passe(pts, nrm, w, ctr, self.n.diag)

    def _verfeinere(self, form, tris, max_pts=3000):
        if isinstance(form, Ebene):
            return self._passe("PLANE", tris)
        pts = self._daten(tris)[0]
        if len(pts) > max_pts:
            pts = pts[np.random.default_rng(0).choice(len(pts), max_pts, replace=False)]
        return self._ausgleichen(form, pts)

    def _ausgleichen(self, form, pts, max_nfev=300):
        try:
            f = form.verfeinere(pts, max_nfev)
        except Exception:
            return form
        if not all(np.all(np.isfinite(np.asarray(v, float))) for v in f.param().values()):
            return form
        return f

    def umgebungen(self, insel, ringe=(1, 2, 3, 5, 8), max_tri=400):
        """Umgebungen der Keiminsel mit wachsender Ringzahl (über Kanten mit Knick < 60°, nur freie Dreiecke).
        Klein zuerst: neben fein vernetzten Nachbarflächen (Radien) bestünde eine große Umgebung sonst fast nur
        aus Dreiecken der Nachbarfläche."""
        # Z10: Schichten der Breitensuche im Kernel (vorher np.union1d/setdiff1d je Ring, 10× langsamer, gleich)
        sch, ende = self._bewerter().ringe(insel, max(ringe), max_tri)
        out = [np.sort(sch[:ende[k]]).astype(np.int64) for k in ringe if ende[k] >= 0]
        letzt = int(ende[ende >= 0][-1])
        if not out or len(out[-1]) != letzt:
            out.append(np.sort(sch[:letzt]).astype(np.int64))
        return [u for u in out if len(u) >= 4]

    def _stichprobe(self, typ, seed, umg, n_max=40, rng=None):
        """
        Minimale Stichproben (Keimdreieck + Partner) statt Ausgleich über die ganze Umgebung – robust gegen fremde
        Dreiecke in der Umgebung:
          Zylinder: Achse = n_Keim × n_Partner, Kreis durch die in die Normalebene projizierten Ecken beider Dreiecke
          Kugel:    Kugel durch die Ecken beider Dreiecke (algebraisch)
          Kegel:    drei Dreiecke: Achse ⊥ Ebene der Normalenspitzen, Spitze = Schnitt der drei Tangentialebenen
        Bewertung: Fläche der Umgebungsdreiecke, die mit 10-facher Toleranz passen, danach Ausgleich der besten.
        Z10: alle Partner zugleich – Formen als Matrix, eine Bewertung aller Formen gegen die Umgebung (Kernel),
        vorher je Partner einzeln (2,2× langsamer, gleiche Formen).
        """
        n = self.n
        rng = rng if rng is not None else np.random.default_rng(seed)
        ns = n.N[seed]
        cosw = n.N[umg] @ ns
        part = umg[(cosw < np.cos(np.radians(1.0))) & (cosw > np.cos(np.radians(75.0)))]
        if len(part) == 0:
            return None
        if len(part) > n_max:
            part = rng.choice(part, n_max, replace=False)
        Nj = n.N[part]
        if typ in ("CYLINDER", "SPHERE"):
            # Ecken von Keim und Partner (6 je Paar); gemeinsame Ecken des Partners zählen nicht doppelt
            Tj = n.T[part]
            V = np.concatenate([np.broadcast_to(n.P[n.T[seed]], (len(part), 3, 3)), n.P[Tj]], axis=1)
            w = np.ones((len(part), 6))
            w[:, 3:] = ~(Tj[:, :, None] == n.T[seed][None, None, :]).any(axis=2)
            if typ == "CYLINDER":
                a = np.cross(ns, Nj)
                la = np.linalg.norm(a, axis=1)
                gut = la >= 1e-9
                a = a / np.maximum(la, 1e-300)[:, None]
                h = np.where((np.abs(a[:, 0]) < 0.9)[:, None], [1.0, 0, 0], [0, 1.0, 0])
                u = np.cross(a, h)
                u /= np.maximum(np.linalg.norm(u, axis=1), 1e-300)[:, None]
                v = np.cross(a, u)
                x, y = np.einsum("kij,kj->ki", V, u), np.einsum("kij,kj->ki", V, v)
                gut &= (np.ptp(x, axis=1) + np.ptp(y, axis=1)) > 0
                M = np.stack([x, y, np.ones_like(x)], axis=2) * w[:, :, None]
                sol = _lstsq_stapel(M, -(x * x + y * y) * w)
                cx, cy = -sol[:, 0] / 2, -sol[:, 1] / 2
                r = np.sqrt(np.maximum(cx * cx + cy * cy - sol[:, 2], 0.0))
                gut &= np.isfinite(r) & (r > 0) & (r <= 20 * n.diag)
                Z = np.c_[cx[:, None] * u + cy[:, None] * v, a, r]
            else:
                M = np.concatenate([2 * V, np.ones((len(part), 6, 1))], axis=2) * w[:, :, None]
                sol = _lstsq_stapel(M, (V * V).sum(axis=2) * w)
                r2 = sol[:, 3] + (sol[:, :3] ** 2).sum(axis=1)
                gut = (r2 > 0) & (r2 <= (20 * n.diag) ** 2)
                Z = np.c_[sol[:, :3], np.sqrt(np.maximum(r2, 0.0))]
        else:  # CONE: Keim, Partner und ein zufälliges drittes Dreieck
            k = part[rng.integers(len(part), size=len(part))]
            N3 = np.stack([np.broadcast_to(ns, Nj.shape), Nj, n.N[k]], axis=1)
            a = np.cross(N3[:, 1] - N3[:, 0], N3[:, 2] - N3[:, 0])
            la = np.linalg.norm(a, axis=1)
            gut = (k != part) & (la >= 1e-9)
            a = a / np.maximum(la, 1e-300)[:, None]
            gut &= np.abs(a @ ns) >= np.sin(np.radians(1.0))
            X3 = n.P[n.T[np.stack([np.full(len(part), seed), part, k], axis=1), 0]]
            det = np.linalg.det(N3)
            gut &= np.abs(det) > 1e-12
            N3s = np.where(gut[:, None, None], N3, np.eye(3))
            sp = np.linalg.solve(N3s, np.einsum("kij,kij->ki", N3s, X3)[:, :, None])[:, :, 0]
            dc = n.C[seed] - sp
            hh = np.einsum("ki,ki->k", dc, a)
            a = np.where((hh < 0)[:, None], -a, a)
            hh = np.abs(hh)
            rr = np.linalg.norm(dc - hh[:, None] * a, axis=1)
            Z = np.c_[sp, a, np.arctan2(rr, hh)]
        if not gut.any():
            return None
        Z = Z[gut]
        ok = self.passt_stapel(typ, Z, umg, 10.0)
        ar = ok @ n.A[umg]
        i_seed = int(np.nonzero(umg == seed)[0][0]) if (umg == seed).any() else -1
        if i_seed >= 0:
            wahl = ok[:, i_seed] & (ar > 0)
        else:
            wahl = self.passt_stapel(typ, Z, np.array([seed]), 10.0)[:, 0] & (ar > 0)
        if not wahl.any():
            return None
        b = int(np.argmax(np.where(wahl, ar, -1.0)))
        best, best_ok = _form_aus_zeile(typ, Z[b]), umg[ok[b]]
        if len(best_ok) >= 2:
            f2 = self._verfeinere(best, best_ok)
            if self.passt(f2, np.array([seed]))[0]:
                return f2
        return best

    def passt_stapel(self, typ, Z, tris, faktor=1.0):
        """Treffer (K, M) von K Formen gleichen Typs (Zeilen von Z) gegen die Dreiecke tris – wie `passt`."""
        return self._bewerter().passt_stapel(typ, Z, tris, faktor * self.tol_d)

    def _kandidat(self, typ, fit_tris, seed):
        form = self._passe(typ, fit_tris)
        if form is None:
            return None
        reg = self.wachse(form, [seed])
        if len(reg) == 0:
            # Umgebung zu gemischt: auf die Dreiecke beschränken, die zur ersten Anpassung passen, und neu anpassen
            ok = fit_tris[self.passt(form, fit_tris)] if len(fit_tris) else fit_tris
            if len(ok) < 3:
                return None
            form = self._passe(typ, ok)
            if form is None:
                return None
            reg = self.wachse(form, [seed])
            if len(reg) == 0:
                return None
        return form, reg

    def _ausbauen(self, form, reg, seed, runden=3):
        for _ in range(runden):
            if len(reg) < 2:
                break
            f2 = self._verfeinere(form, reg)
            r2 = self.wachse(f2, [seed])
            if len(r2) == 0 or len(r2) < len(reg):
                break                                  # Neuanpassung schlechter: beim bisherigen bleiben
            gleich = len(r2) == len(reg)
            form, reg = f2, r2
            if gleich:
                break
        return form, reg

    def erkenne(self):
        n = self.n
        a_ges = float(n.A.sum()) or 1.0
        flach = n.kanten_paare[n.knick < 0.5]                # ebene Inseln (Knick < 0,5°) als Keime
        lab = _komponenten(len(n.T), flach)
        flaeche = np.bincount(lab, weights=n.A)
        reihen = np.argsort(-flaeche, kind="stable")
        mitglieder = _gruppen(lab)
        for k in reihen:
            if self.melder is not None:
                self.melder(self.a_belegt / a_ges,
                            f"Flächen erkennen … {len(self.gebiete)} Flächen")
            tris = mitglieder[k]
            tris = tris[self.frei[tris] & ~self.versucht[tris]]
            if len(tris) == 0:
                continue
            seed = int(tris[np.argmax(n.A[tris])])
            umgs = self.umgebungen(tris)
            fertig = self._keim(seed, tris, umgs)
            if not fertig:
                self.versucht[tris] = True             # nur die Insel selbst (Umgebung kann eigener Keim sein)
                continue
            aus = lambda r: float(np.linalg.norm(np.ptp(n.C[r], axis=0))) + 1e-12
            fertig = [c for c in fertig if not _entartet(c[0], c[1], aus(c[2]))
                      and not (c[0] != "PLANE" and _zu_wenige_richtungen(n.N[c[2]]))] or fertig[:1]
            typ, f, reg = _waehle(fertig, n.A)
            if typ != "PLANE" and len(reg) < 3:
                self.versucht[tris] = True
                continue
            self._uebernehme(typ, f, reg)
        self._grenzen_bereinigen()
        try:
            if self._vereinige_angepasst():
                self._grenzen_bereinigen()
        finally:
            self._helfer_schliessen()
        self._zusammenfassen()
        self._rest()
        self._zusammenhang()
        self._zweiter_durchgang()
        self._grenzen_glaetten()
        return self.gebiete

    def _grenzen_glaetten(self):
        """B-STL-2a: schmale Gebiete, die ganz von den Nachbarformen getragen werden, auflösen (Streifen einer
        Verrundung als eigene „Ebene“), danach Grenzdreiecke zweier Formgebiete nach der Normalen und einer kurzen,
        ruhigen Grenze zuordnen (`kanten_aufbau.streifen_aufloesen`, `grenzen_glaetten`); getrennte Teile trennen."""
        from .kanten_aufbau import grenzen_glaetten, streifen_aufloesen
        lab, self.aufgeloest = streifen_aufloesen(self.n, self.gebiete, self.label, self.tol_d)
        lab, n = grenzen_glaetten(self.n, self.gebiete, lab, self.tol_d, glatt=GLATT)
        n = int((lab != self.label).sum())
        self.geglaettet = n
        if n:
            self.label = lab
            self._neu_ordnen()
            self._zusammenhang()

    def _kandidat_typ(self, typ, seed, tris, umgs):
        """Kandidat eines Typs für den Keim: (typ, Form, Gebiet) oder None. Ebene aus der Insel selbst ab
        2 Dreiecken (4 Ecken; eine schmale Ebene aus zwei langen Dreiecken zwischen tangentialen Zylindern bekam aus
        der gemischten Umgebung keine tragende Ebene → Schein-Zylinder); Zylinder/Kugel/Kegel aus minimalen
        Stichproben; Torus aus Umgebungen wachsender Größe."""
        n = self.n
        if typ == "PLANE":
            ebene_aus = tris if len(tris) >= 2 else (umgs[0] if umgs else tris)
            if len(np.unique(n.T[ebene_aus])) >= 4:
                f = self._passe("PLANE", ebene_aus)
                if f is not None:
                    reg = self.wachse(f, [seed])
                    if len(reg):
                        return ("PLANE", f, reg)
            return None
        if typ != "TORUS":
            if len(umgs):
                f = self._stichprobe(typ, seed, umgs[-1])
                if f is not None:
                    reg = self.wachse(f, [seed])
                    if len(reg):
                        return (typ, f, reg)
            return None
        best = None
        for umg in umgs:
            c = self._kandidat(typ, umg, seed)
            if c is not None and (best is None or n.A[c[1]].sum() > n.A[best[1]].sum()):
                best = c
            if best is not None and len(best[1]) > len(umg):
                break                                  # über die Umgebung hinausgewachsen: Anpassung trägt
        return (typ, best[0], best[1]) if best is not None else None

    def _kandidat_ausgebaut(self, typ, seed, tris, umgs):
        """Kandidat und – vorab, ob er gebraucht wird oder nicht – seine verfeinerte Fassung (`_ausbauen`)."""
        c = self._kandidat_typ(typ, seed, tris, umgs)
        if c is None:
            return None, None
        return c, (c[0],) + tuple(self._ausbauen(c[1], c[2], seed))

    def _keim(self, seed, tris, umgs):
        """Kandidaten eines Keims, verfeinert (Z10). Die vier gekrümmten Typen hängen nur vom Netz und von `frei` ab
        und laufen mit Helfern gleichzeitig; Abbruchregel (einfachere Form trägt weit über die Umgebung) und Auswahl
        der zu verfeinernden Kandidaten werden danach in der alten Reihenfolge angewandt → gleiches Ergebnis."""
        n = self.n
        helfer = self._helfer_holen()
        if helfer is not None:
            auftrag = [helfer.pool.apply_async(_helfer_kandidat, ((typ, seed, tris, umgs),)) for typ in TYPEN[1:]]
        erg = {"PLANE": self._kandidat_ausgebaut("PLANE", seed, tris, umgs)}
        kandidaten = []
        for typ in TYPEN:
            if kandidaten and len(umgs) and max(len(c[2]) for c, _ in kandidaten) > 2 * len(umgs[-1]):
                break                                  # einfachere Form trägt weit über die Umgebung hinaus
            if typ not in erg:
                erg[typ] = (auftrag[TYPEN.index(typ) - 1].get() if helfer is not None
                            else self._kandidat_ausgebaut(typ, seed, tris, umgs))
            if erg[typ][0] is not None:
                kandidaten.append(erg[typ])
        if helfer is not None:
            for a in auftrag:                           # alle fertig, bevor `frei` sich ändert
                a.wait()
        if not kandidaten:
            return None
        amax = max(n.A[c[2]].sum() for c, _ in kandidaten)
        return [b if (len(c[2]) >= 3 or n.A[c[2]].sum() >= 0.5 * amax) else c for c, b in kandidaten]

    def _zusammenhang(self):
        """Gebiete, die über Kanten nicht zusammenhängen (nach Grenzbereinigung oder Zusammenfassen möglich), in
        zusammenhängende Teile mit derselben Form trennen – jedes Teil wird eine eigene Fläche; ein Gebiet aus zwei
        getrennten Stücken ergäbe eine Fläche mit zwei Außenrändern (ungültig)."""
        n = self.n
        kp = n.kanten_paare
        gleich = self.label[kp[:, 0]] == self.label[kp[:, 1]]
        comp = _komponenten(len(n.T), kp[gleich])
        neu = []
        for g in self.gebiete:
            tris = g["dreiecke"]
            teile = _gruppen(comp[tris])
            for t in sorted(teile.values(), key=lambda t: -float(n.A[tris[t]].sum())):
                tt = tris[t]
                neu.append({"typ": g["typ"], "form": g["form"], "dreiecke": tt, "flaeche": float(n.A[tt].sum())})
        if len(neu) != len(self.gebiete):
            self.gebiete = neu
            for i, g in enumerate(self.gebiete):
                self.label[g["dreiecke"]] = i

    def _fehler(self, gebiet, tris):
        """Mittlerer Eckenabstand der Dreiecke `tris` von der Form des jeweiligen Gebiets (∞ ohne Form) und ob sie
        hineinpassen (passt)."""
        if len(tris):
            from .stl_gpu import TYP_NR, _zeilen8
            ug, inv = np.unique(gebiet, return_inverse=True)
            mit = np.array([self.gebiete[g]["form"] is not None for g in ug])
            typen = np.zeros(len(ug), dtype=np.int32)
            Z8 = np.zeros((len(ug), 8))
            for i in np.nonzero(mit)[0]:
                fo = self.gebiete[ug[i]]["form"]
                typen[i] = TYP_NR[fo.typ]
                Z8[i] = _zeilen8(fo.typ, _zeile(fo)[None])[0]
            e, ok = self._bewerter().paare(typen, Z8, inv, tris, self.tol_d)
            ohne = ~mit[inv]
            e[ohne] = np.inf
            ok[ohne] = False
            return e, ok
        return np.zeros(0), np.zeros(0, dtype=bool)

    def _grenzen_bereinigen(self, runden=6):
        """
        Dreiecke an Gebietsgrenzen dem Nachbargebiet geben, dessen Form sie deutlich besser trifft (mittlerer
        Eckenabstand < halb so groß, passt in dessen Toleranz). Beim Wachsen nimmt die zuerst gewachsene Fläche (meist
        die große Ebene) die erste Dreiecksreihe einer tangential anschließenden Rundung mit, weil deren Abweichung
        quadratisch klein ist; die Rundung verlor so 5–20 % ihrer Fläche (Doku 33 § PX4).
        """
        n = self.n
        kp = n.kanten_paare
        for _ in range(runden):
            lab = self.label
            a, b = lab[kp[:, 0]], lab[kp[:, 1]]
            m = (a >= 0) & (b >= 0) & (a != b)
            if not m.any():
                return
            pa = np.unique(np.stack([np.r_[kp[m, 0], kp[m, 1]], np.r_[b[m], a[m]]], axis=1), axis=0)
            t, h = pa[:, 0], pa[:, 1]
            e_eig, _ = self._fehler(lab[t], t)
            e_neu, ok = self._fehler(h, t)
            besser = ok & (e_neu < 0.5 * e_eig)
            if not besser.any():
                return
            t, h, e_neu = t[besser], h[besser], e_neu[besser]
            o = np.lexsort((e_neu, t))                    # je Dreieck das beste Nachbargebiet
            t, h = t[o], h[o]
            erst = np.r_[True, t[1:] != t[:-1]]
            self.label[t[erst]] = h[erst]
            self._neu_ordnen()

    def _gemeinsame_form(self, g, h):
        return self._gemeinsame_form_gh(self.gebiete[g], self.gebiete[h])

    def _gemeinsame_form_gh(self, G, H):
        """Eine Form für die Gebiete G und H zusammen (Ausgleich über alle Ecken), in die ALLE Dreiecke passen – sonst
        None. Probiert die gekrümmten Typen ab dem einfacheren der beiden; der Torus wird ohne Torus-Startwert aus dem
        Seelenkreis geschätzt. Liest nur G, H und das Netz – läuft daher auch in einem Helferprozess (Z10)."""
        n = self.n
        tris = np.r_[G["dreiecke"], H["dreiecke"]]
        start = min(RANG[G["typ"]], RANG[H["typ"]])

        def rms(f, t):
            return float(np.sqrt(np.mean(f.abstand(n.P[np.unique(n.T[t])]) ** 2)))
        # Jedes Teil muss von der gemeinsamen Form ungefähr so gut getroffen werden wie von seiner eigenen: ein kurzer
        # Zylinder passt mit einem Torusband sonst in einen Torus mit falschem Hauptradius (Radienkette zerstört)
        grenze = [max(3.0 * rms(x["form"], x["dreiecke"]), 0.05 * self.tol_d) for x in (G, H)]
        pts_g = n.P[np.unique(n.T[tris])]
        if len(pts_g) > 3000:
            pts_g = pts_g[np.random.default_rng(0).choice(len(pts_g), 3000, replace=False)]

        def rms_pts(f, p):
            return float(np.sqrt(np.mean(f.abstand(p) ** 2)))
        for typ in TYPEN[max(start, 1):]:
            vorlagen = [x["form"] for x in (G, H) if x["typ"] == typ and x["form"] is not None]
            if not vorlagen:
                vorlagen = [self._passe(typ, tris)]
            for f0 in vorlagen:
                if f0 is None:
                    continue
                # Kurzer Ausgleich zuerst (Z9): liegt der RMS danach noch bei > 30 tol_d, ist die Form ein
                # hoffnungsloser Kandidat – der volle Ausgleich (bis 300 Iterationen) lohnt sich nur für die übrigen
                fq = self._ausgleichen(f0, pts_g, 20)
                if rms_pts(fq, pts_g) > 30.0 * self.tol_d:
                    continue
                f = self._ausgleichen(f0, pts_g)
                if typ == "TORUS" and f.R < f.r:
                    continue                               # Spindeltorus (s. _entartet)
                if (self.passt(f, tris).all() and rms(f, G["dreiecke"]) <= grenze[0]
                        and rms(f, H["dreiecke"]) <= grenze[1]):
                    return typ, f, tris
        return None

    def _vereinige_angepasst(self, max_runden=30, knick_max=30.0):
        """
        Benachbarte gekrümmte Gebiete, deren gemeinsamer Rand überwiegend glatt ist (Knick < knick_max auf ≥ 80 % der
        Kanten), zusammenlegen, wenn EINE Form beide trägt (`_gemeinsame_form`). Grob vernetzte Tori zerfallen beim
        Wachsen in Ringbänder, die einzeln als Zylinder oder Kugel passen; zusammen passt nur der Torus. Echte
        Radienketten (Torus an Zylinder, verschiedene Radien) passen nicht in eine Form und bleiben getrennt.
        Rückgabe: True, wenn etwas zusammengelegt wurde.
        """
        n = self.n
        kp = n.kanten_paare
        geaendert = False
        fehlschlag = set()
        for _ in range(max_runden):
            lab = self.label
            a, b = lab[kp[:, 0]], lab[kp[:, 1]]
            m = (a >= 0) & (b >= 0) & (a != b)
            if not m.any():
                break
            ga, gb = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
            ng = len(self.gebiete) + 1
            key = ga * ng + gb
            uk, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
            glatt = np.bincount(inv, weights=(n.knick[m] < knick_max).astype(float)) / cnt
            paare = []
            for k, gl in zip(uk, glatt):
                g, h = int(k // ng), int(k % ng)
                G, H = self.gebiete[g], self.gebiete[h]
                if gl < 0.8 or G["form"] is None or H["form"] is None or "PLANE" in (G["typ"], H["typ"]):
                    continue
                sig = (len(G["dreiecke"]), len(H["dreiecke"]), int(G["dreiecke"][0]), int(H["dreiecke"][0]))
                if sig in fehlschlag:
                    continue
                paare.append((min(G["flaeche"], H["flaeche"]), g, h, sig))
            if not paare:
                break
            paare.sort()                                   # kleine Bruchstücke zuerst
            benutzt = set()
            neu = 0
            # Z10: mit Helferprozessen alle Paare der Runde vorab rechnen (jedes Ergebnis hängt nur von g, h ab);
            # übernommen wird in derselben Reihenfolge und mit derselben Regel wie ohne Helfer → gleiches Ergebnis
            # Gleitendes Fenster: ein Paar geht erst kurz vor seiner Auswertung an einen Helfer und gar nicht, wenn es
            # schon ein zusammengelegtes Gebiet berührt (alle Paare vorab: Messhalterung fein 8 426 statt 5 023 gerechnet, 15,9 s;
            # Fenster 3 / 8 / 20 × Helfer: 13,7 / 12,1 / 12,7 s)
            helfer = self._helfer_holen() if len(paare) >= _HELFER_MIN_AUFGABEN else None
            vorab, naechst = {}, 0
            for i, (_, g, h, sig) in enumerate(paare):
                if helfer is not None:
                    while naechst < len(paare) and naechst < i + 8 * helfer.anzahl:
                        _, g2, h2, _ = paare[naechst]
                        if g2 not in benutzt and h2 not in benutzt:
                            vorab[naechst] = helfer.pool.apply_async(
                                _helfer_gemeinsam, ((self.gebiete[g2], self.gebiete[h2]),))
                        naechst += 1
                auftrag = vorab.pop(i, None)
                if g in benutzt or h in benutzt:
                    continue
                r = auftrag.get() if auftrag is not None else self._gemeinsame_form(g, h)
                if r is None:
                    fehlschlag.add(sig)
                    continue
                typ, f, tris = r
                self.label[tris] = g
                self.gebiete[g] = {"typ": typ, "form": f, "dreiecke": tris, "flaeche": float(n.A[tris].sum())}
                self.gebiete[h] = {"typ": typ, "form": f, "dreiecke": tris[:0], "flaeche": 0.0}
                benutzt |= {g, h}
                neu += 1
            if not neu:
                break
            geaendert = True
            self._neu_ordnen()
        return geaendert

    def _neu_ordnen(self):
        """Gebiete aus dem Label neu aufbauen (leere entfallen, Nummern lückenlos)."""
        n = self.n
        neu, alt_neu = [], {}
        drin = np.nonzero(self.label >= 0)[0]
        je = {k: drin[v] for k, v in _gruppen(self.label[drin]).items()} if len(drin) else {}
        for i, g in enumerate(self.gebiete):
            tris = je.get(i)
            if tris is None or len(tris) == 0:
                continue
            alt_neu[i] = len(neu)
            neu.append({"typ": g["typ"], "form": g["form"], "dreiecke": tris, "flaeche": float(n.A[tris].sum())})
        abb = -np.ones(len(self.gebiete) + 1, dtype=np.int64)
        for i, j in alt_neu.items():
            abb[i] = j
        self.label = np.where(self.label >= 0, abb[self.label], -1)
        self.gebiete = neu

    def _zusammenfassen(self):
        """
        Nach dem Wachsen:
          (1) tangential benachbarte Gebiete gleichen Typs auf DERSELBEN Fläche (Ecken des einen ≤ 3 tol_d von der
              Form des anderen) → ein Gebiet (Keime auf beiden Seiten einer Fläche, die getrennt gewachsen sind);
          (2) Ketten aus ≥ 3 tangential (Knick < 2° auf ≥ 80 % der gemeinsamen Kanten) verbundenen gekrümmten
              Gebieten gleichen Typs mit VERSCHIEDENEN Parametern, deren Rand zu ≥ 60 % aus solchen Nachbarn besteht
              → eine Restfläche (Freiform, die stückweise durch Kegel/Tori angenähert wurde).
        """
        n = self.n
        for runde in range(2):
            lab = self.label
            kp = n.kanten_paare
            a, b = lab[kp[:, 0]], lab[kp[:, 1]]
            m = (a >= 0) & (b >= 0) & (a != b)
            if not m.any():
                return
            ga, gb = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
            tang = n.knick[m] < 2.0
            key = ga * (len(self.gebiete) + 1) + gb
            uk, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
            tcnt = np.bincount(inv, weights=tang.astype(float))
            gleich, kette = [], []
            for k, c, t in zip(uk, cnt, tcnt):
                g, h = int(k // (len(self.gebiete) + 1)), int(k % (len(self.gebiete) + 1))
                G, H = self.gebiete[g], self.gebiete[h]
                if G["typ"] != H["typ"] or G["typ"] in ("PLANE", "OTHER") or G["form"] is None:
                    if G["typ"] == H["typ"] == "PLANE" and G["form"] is not None and t / c >= 0.8:
                        Vh = n.P[np.unique(n.T[H["dreiecke"]])]
                        if float(G["form"].abstand(Vh).max()) <= 3 * self.tol_d:
                            gleich.append((g, h))
                    continue
                Vh = n.P[np.unique(n.T[H["dreiecke"]])]
                Vg = n.P[np.unique(n.T[G["dreiecke"]])]
                if (float(G["form"].abstand(Vh).max()) <= 3 * self.tol_d
                        or float(H["form"].abstand(Vg).max()) <= 3 * self.tol_d):
                    gleich.append((g, h))
                elif t / c >= 0.8:
                    kette.append((g, h))
            if runde == 0:
                paare, ziel = gleich, None
            else:
                rand = np.bincount(np.r_[a[m], b[m]], minlength=len(self.gebiete)).astype(float)
                rand += np.bincount(np.r_[a[(a >= 0) & (b < 0)], b[(b >= 0) & (a < 0)]], minlength=len(self.gebiete))
                kt = np.zeros(len(self.gebiete))
                for g, h in kette:
                    kk = ((ga == g) & (gb == h))
                    kt[g] += kk.sum()
                    kt[h] += kk.sum()
                frag = kt >= 0.6 * np.maximum(rand, 1)
                kette = [(g, h) for g, h in kette if frag[g] and frag[h]]
                paare, ziel = kette, "OTHER"
            if not paare:
                continue
            comp = _komponenten(len(self.gebiete), np.array(paare))
            neu = []
            for k, mem in _gruppen(comp).items():
                if len(mem) == 1 or (ziel == "OTHER" and len(mem) < 3):
                    continue
                mem = sorted(mem.tolist(), key=lambda g: -self.gebiete[g]["flaeche"])
                tris = np.concatenate([self.gebiete[g]["dreiecke"] for g in mem])
                haupt = self.gebiete[mem[0]]
                if ziel == "OTHER":
                    G = {"typ": "OTHER", "form": None, "dreiecke": tris, "flaeche": float(n.A[tris].sum())}
                else:
                    f = self._verfeinere(haupt["form"], tris)
                    G = {"typ": haupt["typ"], "form": f, "dreiecke": tris, "flaeche": float(n.A[tris].sum())}
                for g in mem:
                    self.gebiete[g] = None
                neu.append(G)
            self.gebiete = [g for g in self.gebiete if g is not None] + neu
            self.label[:] = -1
            for i, g in enumerate(self.gebiete):
                self.label[g["dreiecke"]] = i

    # ------------------------------------------------------------------------------------------------------------
    # B-STL (v4.3.0): zweiter Durchgang nach der Erkennung und Vorschläge zum Zusammenfügen (Doku 20, Doku 33 § B-STL)
    # ------------------------------------------------------------------------------------------------------------
    def _ecken(self, tris):
        return self.n.P[np.unique(self.n.T[tris])]

    def _abw(self, form, tris):
        """Größter Eckenabstand der Dreiecke von der Form in tol_d und ob alle Normalen passen (wie `passt`)."""
        if form is None or len(tris) == 0:
            return np.inf, False
        d = float(form.abstand(self._ecken(tris)).max()) / self.tol_d
        cn = np.abs(np.einsum("ij,ij->i", self.n.N[tris], form.normale(self.n.C[tris])))
        return d, bool((cn >= self.cos_t[tris]).all())

    def _paarform(self, G, H, typen=None):
        """Gemeinsame Form zweier Gebiete: je beteiligtem Typ (Restflächen tragen keinen) ein Ausgleich über alle
        Ecken, Startwert die Form des Gebiets dieses Typs. Rückgabe: (typ, form, Abweichung in tol_d, Normalen passen,
        Teile so gut wie einzeln) des Typs mit der kleinsten Abweichung, None ohne Typ. „Teile so gut wie einzeln“
        wie `_gemeinsame_form_gh`: jedes Teil höchstens 3× so weit (RMS) von der gemeinsamen Form wie von seiner
        eigenen (≥ 0,05 tol_d) – schützt Radienketten mit fast gleichen Radien."""
        n = self.n
        tris = np.r_[G["dreiecke"], H["dreiecke"]]
        pts = self._ecken(tris)
        if len(pts) > 1000:
            pts = pts[np.random.default_rng(0).choice(len(pts), 1000, replace=False)]

        def rms(f, t):
            return float(np.sqrt(np.mean(f.abstand(self._ecken(t)) ** 2)))
        best = None
        kand = {x["typ"] for x in (G, H) if x["typ"] != "OTHER" and x["form"] is not None}
        for typ in sorted(kand if typen is None else kand & set(typen), key=RANG.get):
            vorlagen = [x["form"] for x in (G, H) if x["typ"] == typ and x["form"] is not None]
            for f0 in vorlagen:
                if typ == "PLANE":
                    f = self._passe("PLANE", tris)
                else:
                    # kurzer Ausgleich zuerst (wie `_gemeinsame_form_gh`): RMS danach > 30 tol_d → hoffnungslos
                    f = self._ausgleichen(f0, pts, 20)
                    if float(np.sqrt(np.mean(f.abstand(pts) ** 2))) > 30.0 * self.tol_d:
                        continue
                    f = self._ausgleichen(f, pts)
                if f is None or (typ == "TORUS" and f.R < f.r):
                    continue
                abw, nok = self._abw(f, tris)
                if best is None or abw < best[2]:
                    teile = all(rms(f, x["dreiecke"]) <= max(3.0 * rms(x["form"], x["dreiecke"]), 0.05 * self.tol_d)
                                for x in (G, H) if x["form"] is not None and x["typ"] == typ)
                    best = (typ, f, abw, nok, teile)
                if typ == "PLANE":
                    break
        return best

    def _klein(self, G, a_ges):
        return len(G["dreiecke"]) < KLEIN_DREIECKE or G["flaeche"] < KLEIN_ANTEIL * a_ges

    def _paar_bewerten(self, g, h, rand, laenge, knick, freiform=False, nur_sicher=False):
        """Bewertung eines Nachbarpaars für Durchgang und Vorschläge (Form zwischengespeichert, solange beide Gebiete
        unverändert sind). Rückgabe dict: typ, form, abw, nok, teile, art, sicher, guete, laenge, knick, tris.
        sicher: alle Ecken ≤ tol_d, Normalen passen, jedes Teil so gut wie einzeln und NICHT zwei Gebiete unter
        KLEIN_DREIECKE verschiedenen Typs (Komplex grob: 3 + 2 Dreiecke an einer Flächenecke aus zwei CAD-Flächen).
        freiform: zusätzlich die Vereinigung als Freiform-Restfläche bewerten (nur Vorschläge, Güte + 1).
        nur_sicher: nur Typen ausgleichen, die „sicher“ werden können (zweiter Durchgang; eigener Zwischenspeicher)."""
        G, H = self.gebiete[g], self.gebiete[h]
        sig = (int(G["dreiecke"].min()), len(G["dreiecke"]), int(H["dreiecke"].min()), len(H["dreiecke"]))
        cache = self.__dict__.setdefault("_paar_cache_sicher" if nur_sicher else "_paar_cache", {})
        if sig not in cache:
            cache[sig] = self._paar_form_bewerten(G, H, nur_sicher)
        kand = [cache[sig]]
        if freiform and knick < FREIFORM_KNICK:
            fc = self.__dict__.setdefault("_frei_cache", {})
            if sig not in fc:
                fc[sig] = self._freiform_bewerten(G, H)
            kand.append(fc[sig])
        best = None
        klein_rand = min(rand[g], rand[h])
        for r in kand:
            if r is None:
                continue
            r = dict(r)
            r["laenge"], r["knick"] = float(laenge), float(knick)
            r["guete"] = (r["abw"] + knick / 5.0 + max(0.0, 1.0 - laenge / max(klein_rand, 1e-300))
                          + (1.0 if r["art"] == "freiform" else 0.0))
            if best is None or r["guete"] < best["guete"]:
                best = r
        return best

    def _freiform_bewerten(self, G, H):
        """Vorschlag „Freiform“: zwei gekrümmte Gebiete (Bruchstücke einer Freiformfläche, stückweise als Kegel/Torus
        erkannt) als EINE Restfläche, wenn eine B-Spline-Fläche über der Ausgleichsebene die Vereinigung trägt (so baut
        der B-Rep sie als eine Fläche, Z11b Nr. 8). Nie automatisch: tangentiale Cluster mischen in Komplex fein in
        12 von 19 Fällen echte Zylinder/Tori mit hinein (Doku 33 § B-STL). Radienketten (gleicher Querschnittsradius)
        bleiben außen vor."""
        if "PLANE" in (G["typ"], H["typ"]):
            return None
        rg, rh = querschnittsradius(G["typ"], G["form"]), querschnittsradius(H["typ"], H["form"])
        if rg is not None and rh is not None and abs(rg - rh) <= 1e-2 * max(rg, rh):
            return None
        for x in (G, H):
            # trifft ein Teil seine eigene Form exakt (Netzecken eines CAD-Netzes liegen auf der Regelfläche), ist es
            # eine echte Regelfläche und kein Freiform-Bruchstück (Komplex fein: falsche Vorschläge 38 → 16, richtige
            # 136 → 131)
            if x["form"] is not None and self._rms(x["form"], x["dreiecke"]) < FREIFORM_RMS * self.tol_d:
                return None
        tris = np.r_[G["dreiecke"], H["dreiecke"]]
        if len(tris) < 10:
            return None
        from .brep_vorbereitung import Ebenenabbildung, BSplineAbbildung
        X = self._ecken(tris)
        eb = Ebenenabbildung(X, self.n.N[tris])
        if not eb.eindeutig:
            return None
        try:
            b = BSplineAbbildung(eb, (None, None), X, self.tol_d)
        except Exception:                                 # noqa: BLE001 – singulär o. ä.: kein Vorschlag
            return None
        if not np.isfinite(b.abw):
            return None
        return {"typ": "OTHER", "form": None, "abw": float(b.abw) / self.tol_d, "nok": True, "teile": True,
                "art": "freiform", "sicher": False, "tris": tris}

    def _sichere_typen(self, G, H):
        """Typen, deren gemeinsame Form „sicher“ werden kann (Regeln wie in `_paar_form_bewerten`): Typ des größeren
        Flächenanteils, nicht gegen ein exaktes Teil ab KLEIN_DREIECKE, nicht zwei Kleingebiete verschiedenen Typs."""
        if G["typ"] != H["typ"] and len(G["dreiecke"]) < KLEIN_DREIECKE and len(H["dreiecke"]) < KLEIN_DREIECKE:
            return set()
        out = set()
        for typ in {G["typ"], H["typ"]} - {"OTHER"}:
            if sum(x["flaeche"] for x in (G, H) if x["typ"] == typ) < 0.5 * (G["flaeche"] + H["flaeche"]):
                continue
            if any(x["typ"] != typ and x["form"] is not None and len(x["dreiecke"]) >= KLEIN_DREIECKE
                   and self._rms(x["form"], x["dreiecke"]) < FREIFORM_RMS * self.tol_d for x in (G, H)):
                continue
            out.add(typ)
        return out

    def _paar_form_bewerten(self, G, H, nur_sicher=False):
        a_ges = float(self.n.A.sum())
        r = None
        # (b) Kleingebiet: Form des Nachbarn unverändert, alle Ecken ≤ tol_d, Normalen passend
        for kl, gr in ((G, H), (H, G)):
            if self._klein(kl, a_ges) and not self._klein(gr, a_ges) and gr["form"] is not None:
                abw, nok = self._abw(gr["form"], kl["dreiecke"])
                kand = {"typ": gr["typ"], "form": gr["form"], "abw": abw, "nok": nok, "teile": True, "art": "klein",
                        "tris": np.r_[gr["dreiecke"], kl["dreiecke"]]}
                if r is None or abw < r["abw"]:
                    r = kand
        # (a) gleiche Form bzw. (c) Restfläche mit Nachbar: gemeinsamer Ausgleich
        if r is None or not (r["abw"] <= 1.0 and r["nok"]):
            p = self._paarform(G, H, self._sichere_typen(G, H) if nur_sicher else None)
            if p is not None and (r is None or p[2] < r["abw"]):
                art = "gleich" if G["typ"] == H["typ"] else "rest" if "OTHER" in (G["typ"], H["typ"]) else "typ"
                r = {"typ": p[0], "form": p[1], "abw": p[2], "nok": p[3], "teile": p[4], "art": art,
                     "tris": np.r_[G["dreiecke"], H["dreiecke"]]}
        if r is not None:
            # ein Teil ab KLEIN_DREIECKE, das seine eigene Form exakt trifft, behält seinen Typ (Messhalterung fein: eine
            # CAD-Ebene mit 8,8 mm² ging sonst in einem Torus auf)
            exakt_anders = any(x["typ"] != r["typ"] and x["form"] is not None and len(x["dreiecke"]) >= KLEIN_DREIECKE
                               and self._rms(x["form"], x["dreiecke"]) < FREIFORM_RMS * self.tol_d for x in (G, H))
            # der Ergebnistyp muss den größeren Flächenanteil tragen (Messhalterung fein: ein Ebenen-Gebiet aus einer
            # 8,8-mm²-CAD-Ebene und 14 winzigen Torusdreiecken wurde sonst zum Torus der 2-Dreiecks-Nachbarn)
            mehrheit = sum(x["flaeche"] for x in (G, H) if x["typ"] == r["typ"]) >= 0.5 * (G["flaeche"] + H["flaeche"])
            # an einer Ebene wechselt ein Teil den Typ nur mit halber Toleranz (Ebenen haben Vorrang; Messhalterung fein:
            # 1–2-Dreiecks-Torusstücke mit 0,9 tol_d an einer 2-Dreiecks-CAD-Ebene drückten deren Gebiet unter 90 %)
            grenze = TYPWECHSEL_ABW if G["typ"] != H["typ"] and "PLANE" in (G["typ"], H["typ"]) else 1.0
            r["sicher"] = bool(r["abw"] <= grenze and r["nok"] and r["teile"] and not exakt_anders and mehrheit
                               and not (len(G["dreiecke"]) < KLEIN_DREIECKE and len(H["dreiecke"]) < KLEIN_DREIECKE
                                        and G["typ"] != H["typ"]))
        return r

    def _rms(self, form, tris):
        return float(np.sqrt(np.mean(form.abstand(self._ecken(tris)) ** 2)))

    def _randlaengen(self):
        """Randlänge je Gebiet (alle Netzkanten zu anderen Gebieten)."""
        kp, kv = self.n.kanten_paare, self.n.kanten_vert
        a, b = self.label[kp[:, 0]], self.label[kp[:, 1]]
        m = a != b
        L = np.linalg.norm(self.n.P[kv[m, 0]] - self.n.P[kv[m, 1]], axis=1)
        nr = len(self.gebiete)
        return (np.bincount(a[m][a[m] >= 0], weights=L[a[m] >= 0], minlength=nr)
                + np.bincount(b[m][b[m] >= 0], weights=L[b[m] >= 0], minlength=nr))

    def _kandidaten(self, q_max, q_klein=30.0, freiform=False):
        """Nachbarpaare, die eine gemeinsame Fläche sein könnten (Vorfilter ohne Ausgleich, q = größter Eckenabstand
        des einen Gebiets an der Form des anderen in tol_d, kleinere Richtung): große Gebiete mit q ≤ q_max (auch
        verschiedenen Typs: Ebenenstreifen auf einem großen Torus), Kleingebiete und Restflächen mit q ≤ q_klein (eine
        Restfläche ohne Form über die Form des Nachbarn; 30 tol_d wie der Kurztest in `_gemeinsame_form_gh`);
        freiform: dazu alle gekrümmten Paare mit Knick < FREIFORM_KNICK (Vorschlag „Freiform“).
        Rückgabe: Liste (g, h, Grenzlänge, Knick) und Randlängen je Gebiet."""
        paare, laenge, knick, _ = gebietsnachbarn(self.n, self.label)
        rand = self._randlaengen()
        a_ges = float(self.n.A.sum())
        ecken = {}

        def q(i, j):
            f = self.gebiete[i]["form"]
            if f is None:
                return np.inf
            if j not in ecken:
                ecken[j] = self._ecken(self.gebiete[j]["dreiecke"])
            return float(f.abstand(ecken[j]).max()) / self.tol_d
        out = []
        for (g, h), ln, kn in zip(paare.tolist(), laenge, knick):
            G, H = self.gebiete[g], self.gebiete[h]
            if self._klein(G, a_ges) or self._klein(H, a_ges) or "OTHER" in (G["typ"], H["typ"]):
                if not (G["typ"] == H["typ"] == "OTHER") and min(q(g, h), q(h, g)) <= max(q_max, q_klein):
                    out.append((g, h, ln, kn))
            elif min(q(g, h), q(h, g)) <= q_max:
                out.append((g, h, ln, kn))
            elif freiform and kn < FREIFORM_KNICK and "PLANE" not in (G["typ"], H["typ"]):
                out.append((g, h, ln, kn))
        return out, rand

    def _zweiter_durchgang(self, max_runden=10):
        """
        B-STL: nach der Erkennung sichere Fälle zusammenlegen (Rückmeldung des Nutzers: viele kleine Flächen, die
        zusammengehören). Ein Paar wird nur übernommen, wenn die gemeinsame Form ALLE Ecken ≤ tol_d trägt und alle
        Normalen passen:
          (a) gleiche Form: benachbarte Gebiete gleichen Typs, gemeinsamer Ausgleich, jedes Teil so gut wie einzeln;
          (b) Kleingebiet (< KLEIN_DREIECKE Dreiecke oder < KLEIN_ANTEIL der Fläche) in den Nachbarn, dessen Form es
              trägt – die Form des Nachbarn bleibt unverändert (nicht als Restfläche: Z11 Nr. 7 machte den Körper
              ungültig);
          (c) Restfläche mit Nachbargebiet: eine Form für die Vereinigung.
        Je Runde jedes Gebiet höchstens einmal, kürzeste Güte zuerst; danach getrennte Teile trennen (`_zusammenhang`).
        """
        n = self.n
        gesamt = 0
        for _ in range(max_runden):
            kand, rand = self._kandidaten(q_max=3.0)
            bew = []
            for g, h, ln, kn in kand:
                r = self._paar_bewerten(g, h, rand, ln, kn, nur_sicher=True)
                if r is not None and r["sicher"]:
                    bew.append((r["guete"], g, h, r))
            bew.sort(key=lambda x: x[0])
            benutzt = set()
            neu = 0
            for _, g, h, r in bew:
                if g in benutzt or h in benutzt:
                    continue
                tris = r["tris"]
                self.label[tris] = g
                self.gebiete[g] = {"typ": r["typ"], "form": r["form"], "dreiecke": tris,
                                   "flaeche": float(n.A[tris].sum())}
                self.gebiete[h] = {"typ": r["typ"], "form": r["form"], "dreiecke": tris[:0], "flaeche": 0.0}
                benutzt |= {g, h}
                neu += 1
            if not neu:
                break
            gesamt += neu
            self._neu_ordnen()
        if gesamt:
            self._zusammenhang()
        self.zweiter_durchgang = gesamt
        return gesamt

    def vorschlaege(self, q_max=10.0, abw_max=10.0):
        """Vorschläge zum Zusammenfügen für das STL-Fenster: Nachbarpaare, deren gemeinsame Form die Ecken bis
        `abw_max` tol_d trägt, die der zweite Durchgang aber nicht sicher übernimmt. Liste von dicts (g, h, typ, form,
        abw [tol_d], knick [°], laenge [mm], guete, art, n_g, n_h), sortiert nach Güte (kleiner = sicherer)."""
        kand, rand = self._kandidaten(q_max=q_max, freiform=True)
        out = []
        for g, h, ln, kn in kand:
            r = self._paar_bewerten(g, h, rand, ln, kn, freiform=True)
            if r is None or not np.isfinite(r["abw"]) or r["abw"] > abw_max:
                continue
            out.append({"g": g, "h": h, "typ": r["typ"], "form": r["form"], "abw": r["abw"], "knick": r["knick"],
                        "laenge": r["laenge"], "guete": r["guete"], "art": r["art"],
                        "n_g": len(self.gebiete[g]["dreiecke"]), "n_h": len(self.gebiete[h]["dreiecke"])})
        out.sort(key=lambda v: v["guete"])
        return out

    def _uebernehme(self, typ, form, reg):
        self.label[reg] = len(self.gebiete)
        self.frei[reg] = False
        self.gebiete.append({"typ": typ, "form": form, "dreiecke": reg, "flaeche": float(self.n.A[reg].sum())})
        self.a_belegt += self.gebiete[-1]["flaeche"]

    def _rest(self):
        """Übrige Dreiecke → Komponenten über Kanten mit Knick < 30° → Ebene oder Restfläche; Kleinstreste (≤ 2
        Dreiecke) an die bestpassende Nachbarfläche, wenn sie dort hineinpassen (≤ 3 tol_d)."""
        n = self.n
        frei = np.nonzero(self.frei)[0]
        if len(frei) == 0:
            return
        kp = n.kanten_paare
        m = self.frei[kp[:, 0]] & self.frei[kp[:, 1]] & (n.knick < 30.0)
        lab = _komponenten(len(n.T), kp[m])
        for k, tris in _gruppen(lab[frei]).items():
            tris = frei[tris]
            if len(tris) <= 2:
                nb = n.nachbarn_von(tris)
                ziel = [g for g in set(self.label[nb].tolist()) if g >= 0]
                best = None
                for g in ziel:
                    fo = self.gebiete[g]["form"]
                    if fo is None:
                        continue
                    d = float(fo.abstand(n.P[n.T[tris]].reshape(-1, 3)).max())
                    if best is None or d < best[0]:
                        best = (d, g)
                if best is not None and best[0] <= 3.0 * self.tol_d:
                    g = best[1]
                    self.label[tris] = g
                    self.frei[tris] = False
                    self.gebiete[g]["dreiecke"] = np.r_[self.gebiete[g]["dreiecke"], tris]
                    self.gebiete[g]["flaeche"] += float(n.A[tris].sum())
                    continue
            f = self._passe("PLANE", tris) if len(np.unique(n.T[tris])) >= 3 else None
            if f is not None and float(f.abstand(n.P[np.unique(n.T[tris])]).max()) <= self.tol_d:
                self._uebernehme("PLANE", f, tris)
            else:
                self._uebernehme("OTHER", None, tris)


# ----------------------------------------------------------------------------------------------------------------
# Helferprozesse (Z10): die Ausgleichsrechnungen (scipy, MINPACK) halten den GIL – Threads helfen nicht. Große Netze
# verteilen unabhängige Aufgaben (Zusammenlegen je Gebietspaar) auf Prozesse; jeder Helfer baut das Netz einmal aus
# Punkten und Dreiecken nach, `frei` liegt im gemeinsamen Speicher. Ergebnisse werden in der Reihenfolge der Aufgaben
# und mit denselben Regeln übernommen wie ohne Helfer – das Ergebnis hängt nicht von der Zahl der Helfer ab.
# ----------------------------------------------------------------------------------------------------------------
_HELFER_AB_DREIECKE = 20_000     # kleinere Netze: Start der Helfer (~1–2 s) lohnt nicht
_HELFER_MIN_AUFGABEN = 32        # weniger Aufgaben in einer Runde: allein rechnen
_HELFER_ERK = None               # im Helferprozess: Erkenner auf dem nachgebauten Netz


def _helfer_anzahl():
    """Helfer: logische Kerne / 2 − 2 (Hauptprozess, Oberfläche), höchstens 6; Umgebungsvariable FEM_STL_HELFER setzt
    die Zahl (0 = keine Helfer)."""
    v = os.environ.get("FEM_STL_HELFER")
    if v is not None:
        return max(int(v), 0)
    return max(min((os.cpu_count() or 2) // 2 - 2, 6), 0)


def _helfer_start(P, T, diag, alpha, sigma, tol_d, cos_t, shm_name, m):
    global _HELFER_ERK
    from multiprocessing import shared_memory
    netz = Netz.__new__(Netz)
    netz.P, netz.T, netz.diag = P, T, diag
    netz._aufbau()
    e = Erkenner.__new__(Erkenner)
    e.n, e.melder, e.alpha_grad, e.sigma, e.tol_d, e.cos_t = netz, None, alpha, sigma, tol_d, cos_t
    e.bew, e._helfer, e.gebiete, e.a_belegt = None, False, [], 0.0
    e._shm = shared_memory.SharedMemory(name=shm_name)
    e.frei = np.ndarray(m, dtype=bool, buffer=e._shm.buf)
    e.versucht = np.zeros(m, dtype=bool)
    e.label = -np.ones(m, dtype=np.int64)
    _HELFER_ERK = e


def _helfer_kandidat(a):
    return _HELFER_ERK._kandidat_ausgebaut(*a)


def _helfer_gemeinsam(GH):
    return _HELFER_ERK._gemeinsame_form_gh(*GH)


class _Helfer:
    """Prozess-Pool (spawn) ohne Neuladen des Hauptmoduls: das Programm (main.py) lädt sonst in jedem Helfer Qt, VTK
    und PyVista (Sekunden und Hunderte MB je Prozess)."""

    def __init__(self, erk, anzahl):
        import sys
        import multiprocessing as mp
        from multiprocessing import shared_memory
        m = len(erk.n.T)
        self.anzahl = anzahl
        self.shm = shared_memory.SharedMemory(create=True, size=max(m, 1))
        frei = np.ndarray(m, dtype=bool, buffer=self.shm.buf)
        frei[:] = erk.frei
        erk.frei, erk.bew = frei, None                     # Bewerter sieht ab jetzt das geteilte Feld
        haupt = sys.modules["__main__"]
        alt = {k: haupt.__dict__[k] for k in ("__spec__", "__file__") if k in haupt.__dict__}
        try:
            haupt.__spec__ = None
            haupt.__dict__.pop("__file__", None)
            # multiprocessing.Pool startet alle Helfer im Konstruktor (concurrent.futures startet sie einzeln bei
            # späteren Aufträgen – dann schon wieder mit Hauptmodul)
            self.pool = mp.get_context("spawn").Pool(
                anzahl, initializer=_helfer_start,
                initargs=(erk.n.P, erk.n.T, erk.n.diag, erk.alpha_grad, erk.sigma, erk.tol_d, erk.cos_t,
                          self.shm.name, m))
        finally:
            haupt.__dict__.pop("__spec__", None)
            haupt.__dict__.update(alt)

    def map(self, fn, aufgaben):
        """Ergebnisse in der Reihenfolge der Aufgaben, sobald sie vorliegen (Iterator)."""
        return self.pool.imap(fn, aufgaben, chunksize=max(1, min(8, len(aufgaben) // (8 * self.anzahl))))

    def schliesse(self, erk):
        self.pool.terminate()
        self.pool.join()
        erk.frei, erk.bew = np.array(erk.frei), None       # eigenes Feld, bevor der gemeinsame Speicher geht
        self.shm.close()
        self.shm.unlink()


def _entartet(typ, form, ausdehnung):
    """Gekrümmte Form, deren Krümmungsradius das Gebiet um > 20× übersteigt, ist praktisch eben."""
    if typ in ("CYLINDER", "SPHERE"):
        return form.r > 20.0 * ausdehnung
    if typ == "TORUS":
        # Spindeltorus (R < r): auf Freiform-Bruchstücken angepasst, in STEP nur als Rotationsfläche darstellbar
        return min(form.r, form.R + form.r) > 20.0 * ausdehnung or form.R < form.r
    if typ == "CONE":
        return form.phi > np.radians(89.0)
    return False


def _zu_wenige_richtungen(N, min_richtungen=3, grad=1.0):
    """OP3: Eine gekrümmte Fläche (Zylinder, Kugel, Kegel, Torus) belegen mindestens drei verschiedene Dreiecksnormalen.
    Zwei Ebenen mit einer Ecke dazwischen (z. B. 60° am Schnapphaken, 4 Dreiecke) lassen sich mit einem Zylinder
    ausgleichen, sind aber keiner. Weniger als drei Richtungen (Abweichung > 1°) beweisen keine Krümmung."""
    cos_g = np.cos(np.radians(grad))
    reps = []
    for v in np.asarray(N, dtype=float):
        if not any(float(v @ r) > cos_g for r in reps):
            reps.append(v)
            if len(reps) >= min_richtungen:
                return False
    return True


def _waehle(kandidaten, A):
    """Größtes Gebiet; komplexere Form nur, wenn > 10 % größer als die einfachere."""
    kandidaten = sorted(kandidaten, key=lambda c: RANG[c[0]])
    best = kandidaten[0]
    for c in kandidaten[1:]:
        if A[c[2]].sum() > 1.10 * A[best[2]].sum():
            best = c
    return best


def _komponenten(m, paare):
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    paare = np.asarray(paare, dtype=np.int64).reshape(-1, 2)
    if len(paare) == 0:
        return np.arange(m)
    g = coo_matrix((np.ones(len(paare)), (paare[:, 0], paare[:, 1])), shape=(m, m))
    return connected_components(g, directed=False)[1]


def _gruppen(lab):
    o = np.argsort(lab, kind="stable")
    ls = lab[o]
    st = np.r_[0, np.nonzero(np.diff(ls))[0] + 1]
    en = np.r_[st[1:], len(ls)]
    return {int(ls[s]): o[s:e] for s, e in zip(st, en)}


def erkenne_flaechen(netz, melder=None):
    """Netz → (Gebiete, Label je Dreieck, Erkenner). Gebiete: {typ, form, dreiecke, flaeche}."""
    e = Erkenner(netz, melder=melder)
    geb = e.erkenne()
    return geb, e.label, e


# ----------------------------------------------------------------------------------------------------------------
# B-STL (v4.3.0): Nachbarschaft der Gebiete und Flächenketten (STL-Fenster; die B-Rep-Fassung für das Hauptfenster)
# ----------------------------------------------------------------------------------------------------------------
KNICK_TANGENTIAL = 2.0           # Grad: Grenze gilt als tangential (wie `_zusammenfassen`)


def probebau(netz, tris, typ, form, tol):
    """B-STL-2b, Schutz im STL-Fenster: lässt sich das Gebiet (Dreiecke `tris`, erkannte Form) im B-Rep als EINE Fläche
    bauen? Geprüft wird die Trägerfläche ohne Ränder – Regelform: Trägerfläche vorhanden, kein Pol/keine Spitze im
    Gebiet, Netzecken ≤ 10 tol; sonst (Freiform bzw. als Rückfall) die Ausgleichsfläche wie in `baue_koerper`: Parameter
    über der Ebene oder der Netzabwicklung, alle Netzecken ≤ tol, Flächeninhalt der abgebildeten Dreiecke ±5 % (grobe
    Netze: die glatte Fläche ist bis ~2 % größer als die Dreiecke; den genauen Inhalt prüft der Bau mit den Kanten).
    Rückgabe (ok, Grund)."""
    from .brep_vorbereitung import Abbildung, Ebenenabbildung, Netzabbildung, ausgleichsflaeche
    tris = np.asarray(tris)
    X = netz.P[np.unique(netz.T[tris])]
    if typ != "OTHER" and form is not None:
        s = _traegerflaeche(form, netz.C[tris], netz.A[tris])
        if s is not None and not Abbildung(s, typ).achsnah(X, tol).any() and float(np.abs(form.abstand(X)).max()) <= 10 * tol:
            return True, ""
    if len(tris) < FREIFORM_MIN_DREIECKE:
        return True, ""                                   # ein Dreieck ist selbst eine (ebene) Fläche
    basis = Ebenenabbildung(X, netz.N[tris])
    if not basis.eindeutig:
        basis = Netzabbildung(netz.P, netz.T[tris])
        if not basis.ok:
            return False, "über keiner Ebene eindeutig und keine Scheibe/kein Ring"
    V = netz.P[netz.T[tris]]
    ab = ausgleichsflaeche(basis, (None, None), X, tol, dreiecke=V)
    if ab is None:
        return False, "keine Ausgleichsfläche (Netzecken > Toleranz)"
    # Flächeninhalt: Dreiecke (dreifach geteilt) auf die Fläche abgebildet
    B3 = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1], [.5, .5, 0], [0, .5, .5], [.5, 0, .5]], float)
    Q = np.einsum("bk,tkd->tbd", B3, V).reshape(-1, 3)
    S = ab.punkt(*basis.uv(Q)).reshape(len(V), 6, 3)
    teil = ((0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5))
    a = sum(0.5 * np.linalg.norm(np.cross(S[:, j] - S[:, i], S[:, k] - S[:, i]), axis=1).sum() for i, j, k in teil)
    soll = float(netz.A[tris].sum())
    if abs(a / max(soll, 1e-300) - 1.0) > 0.05:
        return False, f"Flächeninhalt der Ausgleichsfläche {100 * (a / soll - 1):+.1f} %"
    return True, ""


GLATT_KNICK = 10.0               # Grad: mittlerer Knick an der Grenze, bis zu dem Stücke als glatt anschließend gelten
GLATT_SPLITTER = 0.3             # Regelform-Stück bis zu diesem Anteil der Freiformfläche, in die es aufgeht
GLATT_KLEIN = 0.005              # Regelform-Bruchstück: höchstens dieser Anteil der Bauteiloberfläche …
GLATT_SPANNE = 15.0              # … und (gekrümmt) Normalen über weniger als so viel Grad


def glatt_zusammenfuegen(netz, gebiete, tol, melder=None):
    """Automatisch zusammenfügen (B-STL-2b, Wunsch des Nutzers): glatt aneinanderliegende Bruchstücke einer gewölbten
    Fläche (mittlerer Knick an der Grenze ≤ GLATT_KNICK) zu einer Freiformfläche vereinen. Regelformen bleiben als
    Aufnahmeflächen erhalten; nur Bruchstücke (siehe `bruchstueck`) gehen in einer Freiform auf (an einer großen
    Freiform nur bis GLATT_SPLITTER ihrer Fläche) oder werden zusammen Freiform. Das Ergebnis darf keinen scharfen inneren Knick enthalten
    (`_an_knicken`) und muss über einer Ebene eindeutig oder eine Scheibe/ein Ring sein (Parameter der Ausgleichsfläche);
    ob die Fläche als eine gebaut werden kann, entscheidet der B-Rep (teilt sonst in wenige Teile). Paare nach Länge der
    gemeinsamen Grenze, in Runden bis nichts mehr dazukommt. Rückgabe (neue Gebietsliste, Zahl der Zusammenlegungen).
    SSBAP02 nach „alle bis Güte 40“: 771 → 227 Gebiete."""
    from .brep_vorbereitung import Ebenenabbildung, Netzabbildung
    a_ges = float(netz.A.sum())
    geb = list(gebiete)
    zahl = 0
    for runde in range(30):
        lab = -np.ones(len(netz.T), dtype=np.int64)
        for i, g in enumerate(geb):
            lab[g["dreiecke"]] = i
        paare, laenge, knick, _ = gebietsnachbarn(netz, lab)
        # größter mittlerer Knick zu einem Nachbarn je Gebiet (Ebene ringsum glatt angeschlossen?)
        knick_max = np.zeros(len(geb))
        np.maximum.at(knick_max, paare[:, 0], knick)
        np.maximum.at(knick_max, paare[:, 1], knick)

        def bruchstueck(j, x):
            """Regelform-Gebiet als Bruchstück einer gewölbten Fläche: klein und – gekrümmt – die Normalen überdecken
            < GLATT_SPANNE (Schalenstücke SSBAP: Median 7–10°, echte Bohrungen/Rundungen Messhalterung, Komplex: 26–80°) bzw.
            – eben – ringsum glatt angeschlossen (eine echte Ebene hat eine scharfe Kante oder ist groß)."""
            if x["flaeche"] > GLATT_KLEIN * a_ges:
                return False
            if x["typ"] == "PLANE":
                return knick_max[j] <= GLATT_KNICK
            N = netz.N[x["dreiecke"]]
            m_ = N.sum(axis=0)
            m_ = m_ / max(np.linalg.norm(m_), 1e-300)
            return 2.0 * float(np.degrees(np.arccos(np.clip(N @ m_, -1.0, 1.0))).max()) < GLATT_SPANNE
        benutzt, neu = set(), 0
        reihe = np.argsort(-laenge).tolist()
        for pos, i in enumerate(reihe):
            g, h = int(paare[i, 0]), int(paare[i, 1])
            if knick[i] > GLATT_KNICK or g in benutzt or h in benutzt:
                continue
            if melder is not None:                        # Abbruch/Fortschritt auch innerhalb einer Runde (Q2)
                melder(min(0.95, 0.1 * runde + 0.1 * pos / len(reihe)), f"Automatisch zusammenfügen … {len(geb) - neu} Gebiete")
            G, H = geb[g], geb[h]
            # eine Regelform geht nur auf, wenn sie ein Bruchstück ist (sonst verschluckte die wachsende Freiform bei Komplex
            # fein alle Rundungen, 188 → 14 Gebiete, bei Messhalterung grob 369 → 97 Zylinder)
            if any(x["typ"] != "OTHER" and not bruchstueck(j, x) for j, x in ((g, G), (h, H))):
                continue
            if G["typ"] == "OTHER" and H["typ"] != "OTHER" and H["flaeche"] > GLATT_SPLITTER * G["flaeche"]                     and G["flaeche"] > GLATT_KLEIN * a_ges:
                continue
            if H["typ"] == "OTHER" and G["typ"] != "OTHER" and G["flaeche"] > GLATT_SPLITTER * H["flaeche"]                     and H["flaeche"] > GLATT_KLEIN * a_ges:
                continue
            tr = np.r_[G["dreiecke"], H["dreiecke"]]
            m = {"typ": "OTHER", "form": None, "dreiecke": tr, "flaeche": float(netz.A[tr].sum())}
            if _an_knicken(netz, m, tol) is not None:
                continue
            X = netz.P[np.unique(netz.T[tr])]
            if not Ebenenabbildung(X, netz.N[tr]).eindeutig and not Netzabbildung(netz.P, netz.T[tr]).ok:
                continue
            geb[g], geb[h] = m, None
            benutzt |= {g, h}
            neu += 1
        geb = [x for x in geb if x is not None]
        zahl += neu
        if melder is not None:
            melder(min(0.95, 0.1 * (runde + 1)), f"Automatisch zusammenfügen … {len(geb)} Gebiete")
        if not neu:
            break
    return geb, zahl


def gebietsnachbarn(netz, label):
    """Nachbarpaare der Gebiete über gemeinsame Netzkanten: (paare (k, 2) mit g < h, gemeinsame Grenzlänge, mittlerer
    Knick längengewichtet in Grad, Anteil der Grenzlänge mit Knick < KNICK_TANGENTIAL)."""
    kp, kv = netz.kanten_paare, netz.kanten_vert
    a, b = label[kp[:, 0]], label[kp[:, 1]]
    m = (a >= 0) & (b >= 0) & (a != b)
    if not m.any():
        return np.zeros((0, 2), dtype=np.int64), np.zeros(0), np.zeros(0), np.zeros(0)
    ga, gb = np.minimum(a[m], b[m]), np.maximum(a[m], b[m])
    L = np.linalg.norm(netz.P[kv[m, 0]] - netz.P[kv[m, 1]], axis=1)
    nmax = int(label.max()) + 2
    uk, inv = np.unique(ga * nmax + gb, return_inverse=True)
    laenge = np.bincount(inv, weights=L)
    knick = np.bincount(inv, weights=netz.knick[m] * L) / np.maximum(laenge, 1e-300)
    tang = np.bincount(inv, weights=L * (netz.knick[m] < KNICK_TANGENTIAL)) / np.maximum(laenge, 1e-300)
    return np.stack([uk // nmax, uk % nmax], axis=1), laenge, knick, tang


def querschnittsradius(typ, form):
    """Radius des Querschnitts einer Rundung: Zylinder r, Torus Nebenradius r, Kugel r; sonst None (keine Radienkette)."""
    if form is None or typ not in ("CYLINDER", "TORUS", "SPHERE"):
        return None
    return float(form.r)


def flaechenkette(start, paare, radius, rel_tol=1e-3):
    """
    Flächenkette ab Fläche `start`: alle Rundungen mit GLEICHEM Querschnittsradius, die über tangentiale Nachbarpaare
    (`paare`, (k, 2)) zusammenhängen – Radienketten wie Zylinder r – Torus (R, r) – Zylinder r (Rohrbogen,
    Kantenverrundung um eine Ecke) bleiben getrennte Flächen, lassen sich aber gemeinsam wählen (eine Auswahl, eine
    Randbedingung). `radius[i]`: Querschnittsradius (`querschnittsradius`) oder None (Ebene, Kegel, Freiform – beendet
    die Kette). Ohne die Radiusbedingung wäre ein glatt verrundetes Teil eine einzige Kette (Testfile_Komplex: 74 von
    79 gekrümmten Flächen). Rückgabe: sortierte Liste der Flächennummern (enthält `start`).
    """
    start = int(start)
    r0 = radius[start]
    if r0 is None:
        return [start]

    def gleich(r):
        return r is not None and abs(r - r0) <= rel_tol * max(abs(r), abs(r0))
    nb = {}
    for i, j in np.asarray(paare, dtype=np.int64).reshape(-1, 2).tolist():
        if i != j and gleich(radius[i]) and gleich(radius[j]):
            nb.setdefault(i, []).append(j)
            nb.setdefault(j, []).append(i)
    kette, offen = {start}, [start]
    while offen:
        for j in nb.get(offen.pop(), ()):
            if j not in kette:
                kette.add(j)
                offen.append(j)
    return sorted(kette)


def gebietskette(netz, gebiete, label, start, anteil=0.8):
    """Flächenkette im STL-Fenster: tangential = Knick < KNICK_TANGENTIAL auf ≥ `anteil` der gemeinsamen Grenze;
    Radius gleich auf 1e-3 relativ oder tol_d (ausgeglichene Radien streuen)."""
    paare, _, _, tang = gebietsnachbarn(netz, label)
    radius = [querschnittsradius(g["typ"], g["form"]) for g in gebiete]
    return flaechenkette(start, paare[tang >= anteil], radius, rel_tol=1e-2)


def tangentiale_flaechenpaare(shape, winkel=KNICK_TANGENTIAL, proben=3):
    """
    Einhängepunkt für das Hauptfenster (B1, Flächenkette per Doppelklick auf einem B-Rep): Paare (i, j) von Flächen,
    die an einer gemeinsamen Kante tangential anschließen (Winkel der Flächennormalen an `proben` inneren Punkten der
    Kante ≤ `winkel` Grad). Flächennummern wie `TopExp.MapShapes(shape, FACE)` = Reihenfolge von build123d
    `Shape.faces()`. Rückgabe: (paare (k, 2) mit i < j, Querschnittsradius je Fläche oder None) – direkt für
    `flaechenkette`.
    """
    from OCP.TopExp import TopExp
    from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_REVERSED
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedMapOfShape
    from OCP.collections import (IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as
                                 TopTools_IndexedDataMapOfShapeListOfShape)
    from OCP.TopoDS import TopoDS
    from OCP.BRep import BRep_Tool
    from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve2d
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus, GeomAbs_Sphere
    fmap = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_FACE, fmap)
    nf = fmap.Extent()
    flaechen = [TopoDS.Face(fmap.FindKey(i)) for i in range(1, nf + 1)]
    adapter = [BRepAdaptor_Surface(f) for f in flaechen]
    radius = [a.Cylinder().Radius() if a.GetType() == GeomAbs_Cylinder else a.Torus().MinorRadius()
              if a.GetType() == GeomAbs_Torus else a.Sphere().Radius() if a.GetType() == GeomAbs_Sphere else None
              for a in adapter]
    kf = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, kf)
    cos_w = np.cos(np.radians(winkel))

    def normale(i, kante, t):
        try:
            c2d = BRepAdaptor_Curve2d(kante, flaechen[i])
        except Exception:                                 # noqa: BLE001 – Kante ohne Parameterkurve auf der Fläche
            return None
        a, b = c2d.FirstParameter(), c2d.LastParameter()
        uv = c2d.Value(a + t * (b - a))
        pr = BRepLProp_SLProps(adapter[i], uv.X(), uv.Y(), 1, 1e-9)
        if not pr.IsNormalDefined():
            return None
        n = pr.Normal()
        v = np.array([n.X(), n.Y(), n.Z()])
        return -v if flaechen[i].Orientation() == TopAbs_REVERSED else v
    paare = set()
    for k in range(1, kf.Extent() + 1):
        kante = TopoDS.Edge(kf.FindKey(k))
        idx = sorted({fmap.FindIndex(f) - 1 for f in kf.FindFromIndex(k)})
        if len(idx) != 2 or BRep_Tool.Degenerated_s(kante):
            continue
        i, j = idx
        if (i, j) in paare:
            continue
        tang = True
        for t in np.linspace(0.0, 1.0, proben + 2)[1:-1]:
            ni, nj = normale(i, kante, t), normale(j, kante, t)
            if ni is None or nj is None or float(ni @ nj) < cos_w:
                tang = False
                break
        if tang:
            paare.add((i, j))
    return np.array(sorted(paare), dtype=np.int64).reshape(-1, 2), radius


def flaechenkette_shape(shape, start, winkel=KNICK_TANGENTIAL):
    """Einhängepunkt B1: Flächenkette auf einem B-Rep ab Fläche `start` (Nummer wie `Shape.faces()`) → Liste der
    Flächennummern. Für viele Abfragen auf demselben Körper `tangentiale_flaechenpaare` einmal rechnen."""
    paare, radius = tangentiale_flaechenpaare(shape, winkel)
    return flaechenkette(start, paare, radius)


# ----------------------------------------------------------------------------------------------------------------
# B-Rep
# ----------------------------------------------------------------------------------------------------------------
_MESSEN = bool(os.environ.get("FEM_STL_ZEIT"))   # Zeit je B-Rep-Schritt sofort ausgeben (Messung)


def _pnt(p):
    from OCP.gp import gp_Pnt
    return gp_Pnt(float(p[0]), float(p[1]), float(p[2]))


def _dir(v):
    from OCP.gp import gp_Dir
    v = _einheit(v)
    return gp_Dir(float(v[0]), float(v[1]), float(v[2]))


def _ax3(p, a, x=None):
    from OCP.gp import gp_Ax3
    if x is None:
        return gp_Ax3(_pnt(p), _dir(a))
    a = _einheit(a)
    x = np.asarray(x, float) - (np.asarray(x, float) @ a) * a
    if np.linalg.norm(x) < 1e-9:
        return gp_Ax3(_pnt(p), _dir(a))
    return gp_Ax3(_pnt(p), _dir(a), _dir(x))


def _traegerflaeche(form, C, w):
    """Trägerfläche (Geom_Surface) aus der erkannten Form. Die Naht periodischer Flächen (u = 0) wird gegenüber dem
    Gebiet gelegt (mittlere Normalenrichtung C, Gewichte w), damit sie möglichst nicht durch die Fläche läuft."""
    from OCP.Geom import (Geom_Plane, Geom_CylindricalSurface, Geom_SphericalSurface, Geom_ConicalSurface,
                          Geom_ToroidalSurface)
    nm = (w[:, None] * form.normale(C)).sum(axis=0) if len(C) else np.zeros(3)
    t = form.typ
    if t == "PLANE":
        return Geom_Plane(_pnt(form.n * form.d), _dir(form.n))
    if t == "CYLINDER":
        return Geom_CylindricalSurface(_ax3(form.x0, form.a, -nm), form.r)
    if t == "SPHERE":
        # Pole quer zur mittleren Normalen (außerhalb kleinerer Kappen), Naht gegenüber
        if np.linalg.norm(nm) < 1e-9:
            return Geom_SphericalSurface(_ax3(form.c, [0, 0, 1.0]), form.r)
        ach = np.cross(nm, [1.0, 0, 0] if abs(_einheit(nm)[0]) < 0.9 else [0, 1.0, 0])
        return Geom_SphericalSurface(_ax3(form.c, ach, -nm), form.r)
    if t == "CONE":
        # OCCT-Kegel: Bezugskreis (Radius > 0) in einer Ebene ⊥ Achse; Radius wächst in Achsrichtung
        phi, a = abs(float(form.phi)) % np.pi, form.a
        if phi > np.pi / 2:
            phi, a = np.pi - phi, -a
        if not 1e-3 < phi < np.pi / 2 - 1e-3:
            return None
        return Geom_ConicalSurface(_ax3(form.s + a, a, -nm), phi, float(np.tan(phi)))
    if t == "TORUS":
        # u-Naht gegenüber der mittleren Radialrichtung (Achse → Punkt), nicht der Normalen: auf der Innenseite des
        # Rings (cos v < 0) zeigt die Normale zur Achse, die Naht läge mitten im Gebiet (Z11b: 72 von 111 gescheiterten
        # Tori bei Messhalterung fein)
        _, rv, rho = form._geo(C)
        rm = (w[:, None] * rv / np.maximum(rho, 1e-300)[:, None]).sum(axis=0) if len(C) else np.zeros(3)
        return Geom_ToroidalSurface(_ax3(form.c, form.a, -rm), form.R, form.r)
    return None


def _auf_formen(X, formen, tol):
    """Liegen die Punkte X auf allen Nachbarflächen (≤ tol)? Eine echte Schnittkante liegt auf beiden."""
    return all(float(f.abstand(X).max()) <= tol for f in formen)


def _kanten_geometrie(pts, tol, geschlossen, formen=()):
    """Kurve für eine Kette (Punkte von Knoten zu Knoten): ("linie",), ("kreis", mitte, normale, x, r, t_ende) oder
    ("polygon",). Gerade/Kreis nur, wenn ALLE Punkte ≤ tol auf der Kurve liegen und Zwischenpunkte der Kurve ≤ tol auf
    den Nachbarflächen `formen` (drei Punkte liegen immer auf einem Kreis – ohne diese Prüfung würde jede Knickecke
    aus zwei Netzkanten ein Bogen)."""
    k = len(pts)
    if not geschlossen:
        d = pts[-1] - pts[0]
        L = np.linalg.norm(d)
        if L > 0:
            e = d / L
            q = pts - pts[0]
            off = np.linalg.norm(q - np.outer(q @ e, e), axis=1)
            if k == 2:
                return ("linie",)                      # gleiche Geometrie wie ein Polygonzug aus einem Stück
            if off.max() <= tol and np.all(np.diff(q @ e) > 0):
                mitten = 0.5 * (pts[1:] + pts[:-1])
                if _auf_formen(mitten, formen, tol):
                    return ("linie",)
    q = pts[:-1] if geschlossen else pts
    if len(q) >= 3:
        c0 = q.mean(axis=0)
        _, sv, Vt = np.linalg.svd(q - c0, full_matrices=False)
        nrm = Vt[2]
        if np.all(np.abs((q - c0) @ nrm) <= tol) and sv[1] > 0:
            u, v = Vt[0], Vt[1]
            cx, cy, r = _kreis2d((q - c0) @ u, (q - c0) @ v)
            m = c0 + cx * u + cy * v
            if np.isfinite(r) and r > 0 and np.all(np.abs(np.linalg.norm(q - m, axis=1) - r) <= tol):
                x = _einheit(pts[0] - m)
                y = np.cross(nrm, x)
                ang = np.unwrap(np.arctan2((pts - m) @ y, (pts - m) @ x))
                if ang[1] < ang[0]:
                    nrm, y, ang = -nrm, -y, -ang
                # Winkelschritt je Netzkante ≤ 60°: ein Kreis durch eine kurze Zickzack-Kette (Treppe am Gebietsrand) liegt
                # z. B. als Rohrquerschnitt ganz auf einem Torus, umrundet ihn aber fast (Z11b: Schleifen in (u, v),
                # selbstüberschneidende Drähte)
                if np.all(np.diff(ang) > 0) and np.all(np.diff(ang) <= np.pi / 3):
                    t_ende = 2 * np.pi if geschlossen else float(ang[-1])
                    if (geschlossen and abs(ang[-1] - 2 * np.pi) < 1e-3) or (not geschlossen and t_ende < 2 * np.pi):
                        tt = (ang[:-1, None] + np.diff(ang)[:, None] * np.array([0.25, 0.5, 0.75])[None, :]).ravel()
                        X = m + r * (np.cos(tt)[:, None] * x + np.sin(tt)[:, None] * y)
                        if _auf_formen(X, formen, tol):
                            return ("kreis", m, nrm, x, r, t_ende)
    return ("polygon",)


class _Baukasten:
    """Gemeinsame Ecken und Kanten für alle Flächen (je Netzknoten eine Ecke, je Kette eine Kante)."""

    def __init__(self, P, tol):
        from OCP.BRep import BRep_Builder
        self.P = P
        self.tol = tol
        self.B = BRep_Builder()
        self.ecken = {}
        self.n_typ = {"linie": 0, "kreis": 0, "polygon": 0}
        self.plan = None                    # kanten_aufbau.Kantenplan (Eckpunkte und Kurven, B-STL-2a)

    def ecke(self, i):
        from OCP.TopoDS import TopoDS_Vertex
        v = self.ecken.get(i)
        if v is None:
            p, t = self.plan.ecken.get(int(i), (self.P[i], self.tol)) if self.plan is not None else (self.P[i], self.tol)
            v = TopoDS_Vertex()
            self.B.MakeVertex(v, _pnt(p), max(t, self.tol))
            self.ecken[i] = v
        return v

    def kante(self, idx, formen=(), geplant=None):
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCP.Geom import Geom_Circle, Geom_BSplineCurve
        from OCP.gp import gp_Ax2
        from OCP.collections import Array1_gp_Pnt, Array1_double, Array1_int
        if geplant is not None:
            e = self._kante_geplant(idx, geplant)
            if e is not None:
                return e
        pts = self.P[idx]
        if self.plan is not None:
            pts = pts.copy()
            for j in (0, -1):
                pts[j] = self.plan.ecken.get(int(idx[j]), (pts[j],))[0]
        k_pts = len(idx)
        geschlossen = idx[0] == idx[-1]
        v0, v1 = self.ecke(idx[0]), self.ecke(idx[-1])
        g = _kanten_geometrie(pts, self.tol, geschlossen, formen)
        me = None
        if g[0] == "linie":
            me = BRepBuilderAPI_MakeEdge(v0, v1)
            e = pts[-1] - pts[0]
            L = float(np.linalg.norm(e))
            t = np.r_[0.0, np.clip((pts[1:-1] - pts[0]) @ (e / L), 0.0, L), L] if k_pts > 2 else np.array([0.0, L])
            # Kurvendaten für die Parameterkurven (brep_vorbereitung): Parameter der Netzpunkte auf der 3D-Kurve
            self.kurve = ("linie", pts[0].copy(), e / L, t)
        elif g[0] == "kreis":
            _, m, nrm, x, r, t_ende = g
            kr = Geom_Circle(gp_Ax2(_pnt(m), _dir(nrm), _dir(x)), float(r))
            me = BRepBuilderAPI_MakeEdge(kr, v0, v1, 0.0, float(t_ende))
            if not me.IsDone():
                g, me = ("polygon",), None
            else:
                y = np.cross(nrm, x)
                t = np.unwrap(np.arctan2((pts - m) @ y, (pts - m) @ x))
                t = t - t[0]
                t[-1] = float(t_ende)
                self.kurve = ("kreis", np.asarray(m, float), np.asarray(x, float), y, float(r), pts[[0, -1]].copy(), t)
        if me is None:
            # Polygonzug als B-Spline Grad 1 (Parameter = Bogenlänge)
            s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))]
            n = len(pts)
            pol = Array1_gp_Pnt(1, n)
            for i in range(n):
                pol.SetValue(i + 1, _pnt(pts[i]))
            kn = Array1_double(1, n)
            mu = Array1_int(1, n)
            for i in range(n):
                kn.SetValue(i + 1, float(s[i]))
                mu.SetValue(i + 1, 2 if i in (0, n - 1) else 1)
            kurve = Geom_BSplineCurve(pol, kn, mu, 1)
            me = BRepBuilderAPI_MakeEdge(kurve, v0, v1, 0.0, float(s[-1]))
            self.kurve = ("polygon", pts, s)
        if not me.IsDone():
            raise RuntimeError(f"Kante ({g[0]}, {len(idx)} Punkte) konnte nicht erzeugt werden.")
        self.n_typ[g[0]] += 1
        return me.Edge()

    def _kante_geplant(self, idx, k):
        """Kante aus dem Kantenplan (B-STL-2a): Gerade/Kreis exakt auf den Formen, Polygonzug durch die auf die Formen
        gezogenen Punkte; Enden in den geplanten Eckpunkten. None → bisheriger Weg."""
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
        from OCP.Geom import Geom_Circle, Geom_BSplineCurve
        from OCP.gp import gp_Ax2
        from OCP.collections import Array1_gp_Pnt, Array1_double, Array1_int
        v0, v1 = self.ecke(idx[0]), self.ecke(idx[-1])
        Y = k["Y"]
        if k["art"] == "linie":
            _, p0, e = k["kurve"]
            me = BRepBuilderAPI_MakeEdge(v0, v1)
            self.kurve = ("linie", p0.copy(), e, np.asarray(k["t"], float))
        elif k["art"] == "kreis":
            _, m, nrm, x, r = k["kurve"]
            t = np.asarray(k["t"], float)
            kr = Geom_Circle(gp_Ax2(_pnt(m), _dir(nrm), _dir(x)), float(r))
            me = BRepBuilderAPI_MakeEdge(kr, v0, v1, 0.0, float(t[-1]))
            self.kurve = ("kreis", np.asarray(m, float), np.asarray(x, float), np.cross(nrm, x), float(r),
                          np.array([Y[0], Y[-1]]), t)
        else:
            if len(Y) < 2:
                return None
            s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Y, axis=0), axis=1))]
            if np.any(np.diff(s) <= 0):
                return None
            n = len(Y)
            pol = Array1_gp_Pnt(1, n)
            kn = Array1_double(1, n)
            mu = Array1_int(1, n)
            for i in range(n):
                pol.SetValue(i + 1, _pnt(Y[i]))
                kn.SetValue(i + 1, float(s[i]))
                mu.SetValue(i + 1, 2 if i in (0, n - 1) else 1)
            me = BRepBuilderAPI_MakeEdge(Geom_BSplineCurve(pol, kn, mu, 1), v0, v1, 0.0, float(s[-1]))
            self.kurve = ("polygon", Y, s)
        if not me.IsDone():
            return None
        self.n_typ[k["art"]] += 1
        return me.Edge()


def _ketten(T, topo):
    """Grenzen zwischen den Gebieten (Label je Dreieck `topo`) als Ketten von Knoten zu Knoten.
    Rückgabe: Liste (Punktindizes, Gebiet links, Gebiet rechts) – links = das Gebiet, dessen Dreiecke die Kette in
    Punktreihenfolge durchlaufen; dazu die Ketten je Gebiet."""
    m = len(T)
    Eg = np.stack([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]], axis=1).reshape(-1, 2)
    tri = np.repeat(np.arange(m), 3)
    n_p = int(T.max()) + 1
    key_g = Eg[:, 0] * n_p + Eg[:, 1]
    key_r = Eg[:, 1] * n_p + Eg[:, 0]
    o = np.argsort(key_g)
    pos = np.searchsorted(key_g[o], key_r)
    gegen = tri[o[np.minimum(pos, len(o) - 1)]]          # Dreieck auf der anderen Seite der Kante
    g_eig, g_geg = topo[tri], topo[gegen]
    grenz = g_eig != g_geg
    hu, hv, hg, hh = Eg[grenz, 0], Eg[grenz, 1], g_eig[grenz], g_geg[grenz]
    # Knoten: Netzpunkte, an denen ≥ 3 Gebiete zusammenkommen oder an denen ein Gebietspaar nicht genau zwei
    # Grenzkanten hat
    vl = np.unique(np.stack([np.r_[hu, hu], np.r_[hg, hh]], axis=1), axis=0)
    zahl = np.bincount(vl[:, 0], minlength=n_p)
    knoten = zahl >= 3
    eins = hg < hh                                          # jede ungerichtete Grenzkante einmal
    eu, ev = hu[eins], hv[eins]
    paar = hg[eins].astype(np.int64) * (int(topo.max()) + 1) + hh[eins]
    vp = np.stack([np.r_[eu, ev], np.r_[paar, paar]], axis=1)
    uq, cnt = np.unique(vp, axis=0, return_counts=True)
    knoten[uq[cnt != 2, 0]] = True
    links = {(int(u), int(v)): int(g) for u, v, g in zip(hu, hv, hg)}
    adj = {}
    for i, (u, v, p) in enumerate(zip(eu.tolist(), ev.tolist(), paar.tolist())):
        adj.setdefault((u, p), []).append(i)
        adj.setdefault((v, p), []).append(i)
    besucht = np.zeros(len(eu), dtype=bool)
    eu_l, ev_l, p_l = eu.tolist(), ev.tolist(), paar.tolist()

    def laufe(start, e):
        p = p_l[e]
        pts = [start]
        cur = start
        while True:
            besucht[e] = True
            cur = ev_l[e] if eu_l[e] == cur else eu_l[e]
            pts.append(cur)
            if knoten[cur] or cur == start:
                break
            weiter = [x for x in adj[(cur, p)] if not besucht[x]]
            if not weiter:
                break
            e = weiter[0]
        return pts

    ketten = []
    for i in range(len(eu)):
        if besucht[i]:
            continue
        if knoten[eu_l[i]]:
            ketten.append(laufe(eu_l[i], i))
        elif knoten[ev_l[i]]:
            ketten.append(laufe(ev_l[i], i))
    for i in range(len(eu)):                                # geschlossene Ketten ohne Knoten (z. B. Bohrungsrand)
        if not besucht[i]:
            ketten.append(laufe(eu_l[i], i))
    out = []
    for pts in ketten:
        g = links[(pts[0], pts[1])]
        h = links[(pts[1], pts[0])]
        out.append((np.asarray(pts, dtype=np.int64), g, h))
    return out


def _drahte(ketten_g):
    """Orientierte Ketten eines Gebiets [(start, ende, kante, vorwärts)] → geschlossene Schleifen (Listen)."""
    ab = {}
    for k in ketten_g:
        ab.setdefault(k[0], []).append(k)
    schleifen = []
    while ab:
        s0 = next(iter(ab))
        k = ab[s0].pop()
        if not ab[s0]:
            del ab[s0]
        schl = [k]
        while k[1] != s0:
            nxt = ab.get(k[1])
            if not nxt:
                break                                       # offen – ShapeFix soll es versuchen
            k = nxt.pop()
            if not nxt:
                del ab[k[0]]
            schl.append(k)
        schleifen.append(schl)
    # Berührt sich der Rand in einem Knoten selbst (Gebiet hängt dort nur über eine Ecke zusammen), zerfällt er oben in
    # zwei Schleifen, die beide wie Außenränder umlaufen → OCCT „InvalidImbricationOfWires“, ShapeFix_Face behielt
    # davon nur ein Stückchen (Zylinder r = 1 mm im Testfile_Komplex: 66,9 → 0,01 mm²). Solche Schleifen am
    # gemeinsamen Knoten zu einem Draht verbinden.
    verbunden = True
    while verbunden and len(schleifen) > 1:
        verbunden = False
        for i in range(len(schleifen)):
            knoten_i = {k[0] for k in schleifen[i]}
            for j in range(i + 1, len(schleifen)):
                s_j = schleifen[j]
                pos_j = next((p for p, k in enumerate(s_j) if k[0] in knoten_i), None)
                if pos_j is None or s_j[-1][1] != s_j[0][0]:
                    continue
                v = s_j[pos_j][0]
                pos_i = next(p for p, k in enumerate(schleifen[i]) if k[0] == v)
                s_i = schleifen[i]
                schleifen[i] = s_i[:pos_i] + s_j[pos_j:] + s_j[:pos_j] + s_i[pos_i:]
                del schleifen[j]
                verbunden = True
                break
            if verbunden:
                break
    return schleifen


def _flaeche(shape):
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    gp = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, gp)
    return float(gp.Mass())


def _nur_eigene_kanten(f, drahte):
    """Benutzt die Fläche f nur Kanten aus den Drähten (ShapeFix hat keine gemeinsame Kante ersetzt; neue Nahtkanten
    innerhalb der Fläche sind erlaubt, wenn sie zweimal vorkommen)?"""
    from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedMapOfShape
    from OCP.TopExp import TopExp
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.BRep import BRep_Tool
    from OCP.TopoDS import TopoDS
    alt = TopTools_IndexedMapOfShape()
    for w in drahte:
        TopExp.MapShapes_s(w, TopAbs_EDGE, alt)
    neu = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(f, TopAbs_EDGE, neu)
    for i in range(1, neu.Extent() + 1):
        e = neu.FindKey(i)
        if not alt.Contains(e) and not BRep_Tool.IsClosed_s(TopoDS.Edge(e), f):
            return False
    return all(neu.Contains(alt.FindKey(i)) for i in range(1, alt.Extent() + 1))


def _gueltig(shape):
    """BRepCheck_Analyzer (parallel, gleiches Ergebnis wie seriell, auf mehreren Kernen deutlich schneller)."""
    from OCP.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape, True, True).IsValid())


def _volumen(shape):
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    gp = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, gp)
    return float(gp.Mass())


FREIFORM_MIN_DREIECKE = 2         # Freiform-Gebiete ab so vielen Dreiecken als eine Ausgleichsfläche (B-STL-2b; vorher 10)
FREIFORM_VARIANTEN = ("rand", "netz")  # Reihenfolge der Ausgleichsflächen je Freiformgebiet (siehe freiform_flaeche)
STUETZ_TEILUNG = 40.0             # Stützabstand = Gebietsausdehnung / STUETZ_TEILUNG (gröber als die Knoten: Fläche schwingt)


def _nachbar_graph(netz, tr):
    """Dreiecke tr eines Gebiets → dünnbesetzte Nachbarmatrix (gemeinsame Kante)."""
    import scipy.sparse as sp
    kp = netz.kanten_paare
    pos = -np.ones(len(netz.T), dtype=np.int64)
    pos[tr] = np.arange(len(tr))
    m = (pos[kp[:, 0]] >= 0) & (pos[kp[:, 1]] >= 0)
    a, b = pos[kp[m, 0]], pos[kp[m, 1]]
    return sp.coo_matrix((np.ones(2 * len(a)), (np.r_[a, b], np.r_[b, a])), shape=(len(tr), len(tr))).tocsr()


def _an_engstelle(netz, tr):
    """Eingeschnürtes Gebiet an einer doppelt besuchten Randecke teilen: die Dreiecksfächer um diese Ecke sind Keime,
    jedes Dreieck geht an den im Dreiecksgraphen näheren Keim. Zwei zusammenhängende Teile oder None."""
    from scipy.sparse.csgraph import connected_components, dijkstra
    Tg = netz.T[tr]
    E = np.vstack([Tg[:, [0, 1]], Tg[:, [1, 2]], Tg[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(E, axis=1), axis=0, return_inverse=True, return_counts=True)
    R = E[cnt[inv.ravel()] == 1]
    w, c = np.unique(R[:, 0], return_counts=True)
    if not (c > 1).any():
        return None
    v = int(w[np.argmax(c)])
    um = np.nonzero((Tg == v).any(axis=1))[0]
    n_f, lab_f = connected_components(_nachbar_graph(netz, tr[um]))
    if n_f < 2:
        return None
    W = _nachbar_graph(netz, tr)
    d = np.stack([dijkstra(W, indices=um[lab_f == k], min_only=True) for k in (0, 1)])
    seite = d[1] < d[0]
    teile = (tr[~seite], tr[seite])
    if any(len(t) == 0 or connected_components(_nachbar_graph(netz, t))[0] != 1 for t in teile):
        return None
    return teile


def _halbieren(netz, tr):
    """Gebiet entlang eines kurzen Schnitts in zwei zusammenhängende Hälften teilen: Vorzeichen des Fiedler-Vektors
    (zweiter Eigenvektor der Laplace-Matrix des Dreiecksgraphen) um seinen Median, ab 3 000 Dreiecken die Differenz der
    Graphabstände zu zwei entfernten Keimen; Splitter einer Seite gehen zur anderen. None, wenn das nicht aufgeht."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components
    from scipy.sparse.csgraph import dijkstra
    if len(tr) < 4:
        return None
    W = _nachbar_graph(netz, tr)
    if len(tr) <= 3000:
        L = (sp.diags(np.asarray(W.sum(axis=1)).ravel()) - W).toarray()
        f = np.linalg.eigh(L)[1][:, 1]
    else:
        # große Gebiete (B-STL-2b, SSBAP: 5 000 Dreiecke): zwei möglichst entfernte Dreiecke als Keime, Differenz der
        # Graphabstände statt des Fiedler-Vektors (die dichte Eigenwertrechnung wäre zu teuer)
        a0 = int(np.argmax(dijkstra(W, indices=0, unweighted=True)))
        da = dijkstra(W, indices=a0, unweighted=True)
        b0 = int(np.argmax(da))
        f = da - dijkstra(W, indices=b0, unweighted=True)
    seite = f > np.median(f)
    for _ in range(4):
        geaendert = False
        for s_ in (False, True):
            idx = np.nonzero(seite == s_)[0]
            if len(idx):
                n_, lab_ = connected_components(_nachbar_graph(netz, tr[idx]))
                if n_ > 1:
                    seite[idx[lab_ != np.argmax(np.bincount(lab_))]] = not s_
                    geaendert = True
        if not geaendert:
            break
    teile = (tr[~seite], tr[seite])
    if any(len(t) == 0 or connected_components(_nachbar_graph(netz, t))[0] != 1 for t in teile):
        return None
    return teile


def _eingeschnuert(Tg):
    """Läuft der Gebietsrand zweimal durch dieselbe Ecke? (Der Draht berührt sich dort selbst – die Fläche ist für
    OpenCASCADE ungültig; SSBAP: 3 Freiformgebiete mit 79–210 Dreiecken.)"""
    E = np.vstack([Tg[:, [0, 1]], Tg[:, [1, 2]], Tg[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(E, axis=1), axis=0, return_inverse=True, return_counts=True)
    R = E[cnt[inv.ravel()] == 1]
    return len(np.unique(R[:, 0])) != len(R)


def _frei_passt(netz, tr, tol):
    """Trägt eine Ausgleichsfläche (Ebene bzw. Netzabwicklung, Stützpunkte) das Gebiet? Ergebnis zwischengespeichert
    wie in der Trägerstufe von baue_koerper."""
    from .brep_vorbereitung import Ebenenabbildung, Netzabbildung, ausgleichsflaeche
    sp_ = netz.__dict__.setdefault("_frei_speicher", {})
    schl = ("passt", tr.tobytes(), tol)
    if schl not in sp_:
        X = netz.P[np.unique(netz.T[tr])]
        basis = Ebenenabbildung(X, netz.N[tr])
        if not basis.eindeutig:
            basis = Netzabbildung(netz.P, netz.T[tr])
        sp_[schl] = bool((getattr(basis, "eindeutig", False) or getattr(basis, "ok", False)) and ausgleichsflaeche(
            basis, (None, None), X, tol, dreiecke=netz.P[netz.T[tr]]) is not None)
    return sp_[schl]


KNICK_TEILEN = 45.0               # Grad: innere Kanten, an denen ein Gebiet getrennt wird (B-STL-2b, siehe _an_knicken)
FREMD_WINKEL = 60.0               # Grad: Dreieck passt nicht zur Form, wenn seine Normale so weit von ihrer abweicht
FREMD_ANTEIL = 0.10               # ein Formgebiet wird getrennt, wenn solche Dreiecke diesen Flächenanteil haben


def _an_knicken(netz, g, tol):
    """Gebiet mit scharfen inneren Kanten an diesen trennen (B-STL-2b): eine Ausgleichsfläche liefe glatt über den
    Knick (SSBAP: 6 Seiten und Boden einer Sechskanttasche als „Zylinder“ erkannt – alle Ecken liegen auf dem Umkreis –,
    als eine Fläche nicht einzeln wählbar). Freiform mit einem Knick ab KNICK_TEILEN; ein Formgebiet nur, wenn Dreiecke
    mit Normale > FREMD_WINKEL neben der Formnormalen ≥ FREMD_ANTEIL seiner Fläche haben (Boden der Tasche: 90°; ein
    Kegel mit Spitzenfächer oder eine Ebene mit einem abgeknickten Splitter bleiben ganz). Teile, deren Ecken ≤ tol in einer
    Ebene liegen, werden Ebenen, die übrigen Freiform. Liste neuer Gebiete oder None."""
    from scipy.sparse.csgraph import connected_components
    import scipy.sparse as sp
    tr = g["dreiecke"]
    if len(tr) < 2:
        return None
    kp = netz.kanten_paare
    pos = -np.ones(len(netz.T), dtype=np.int64)
    pos[tr] = np.arange(len(tr))
    m = (pos[kp[:, 0]] >= 0) & (pos[kp[:, 1]] >= 0)
    a, b = kp[m, 0], kp[m, 1]
    w = np.degrees(np.arccos(np.clip(np.einsum("ij,ij->i", netz.N[a], netz.N[b]), -1.0, 1.0)))
    if not len(w) or w.max() < KNICK_TEILEN:
        return None
    if g["typ"] != "OTHER":
        if g["form"] is None:
            return None
        nf = g["form"].normale(netz.C[tr])
        dev = np.degrees(np.arccos(np.clip(np.abs(np.einsum("ij,ij->i", nf, netz.N[tr])), 0.0, 1.0)))
        if netz.A[tr][dev > FREMD_WINKEL].sum() < FREMD_ANTEIL * netz.A[tr].sum():
            return None
    glatt = w < KNICK_TEILEN
    W = sp.coo_matrix((np.ones(2 * glatt.sum()), (np.r_[pos[a[glatt]], pos[b[glatt]]], np.r_[pos[b[glatt]], pos[a[glatt]]])),
                      shape=(len(tr), len(tr)))
    n_k, lab_k = connected_components(W.tocsr())
    if n_k < 2:
        return None
    teile = []
    for k in range(n_k):
        t = tr[lab_k == k]
        X = netz.P[np.unique(netz.T[t])]
        e = Ebene.passe(X, netz.N[t], netz.A[t])
        if float(e.abstand(X).max()) <= tol:
            teile.append({"typ": "PLANE", "form": e, "dreiecke": t, "flaeche": float(netz.A[t].sum())})
        else:
            teile.append({"typ": "OTHER", "form": None, "dreiecke": t, "flaeche": float(netz.A[t].sum())})
    return teile


def _freiform_teilen(netz, gebiete, label, tol, ausser=(), zusaetzlich=()):
    """B-STL-2b: zuerst Gebiete mit scharfen inneren Kanten an diesen trennen (`_an_knicken`). Freiformgebiete, deren
    Ausgleichsfläche (40 Knoten je Richtung) nicht trägt, entlang kurzer Schnitte in
    wenige Teile teilen (eingeschnürter Rand: an der Engstelle, bis 6 Schnitte tief, `_an_engstelle`; sonst bis 5 Ebenen
    `_halbieren`), wenn dann jeder Teil getragen wird – statt Dreiecken bzw. statt
    einer Fläche mit 96 × 44 Polen (Messhalterung-Ring mit 73 Dreiecken: 4 224 Pole, Vernetzen allein 10 s; geteilt 608 und 800
    Pole). `zusaetzlich`: Gebiete, die auch dann geteilt werden, wenn die Ausgleichsfläche sie trägt (ihre Fläche scheiterte
    mit und ohne Kantenplan, z. B. eingeschnürter Rand). Rückgabe (Gebiete, Label, Eltern: neues Gebiet → geteiltes
    Gebiet); dieselben Objekte, wenn nichts geteilt wird."""
    neu, eltern = None, {}
    for gi, g in enumerate(gebiete):
        tr = g["dreiecke"]
        if gi in ausser:
            continue
        kt = _an_knicken(netz, g, tol)
        if kt is not None:
            if neu is None:
                neu, label = list(gebiete), np.asarray(label).copy()
            neu[gi] = kt[0]
            for x in kt[1:]:
                eltern[len(neu)] = gi
                label[x["dreiecke"]] = len(neu)
                neu.append(x)
            continue
        if g["typ"] != "OTHER" or len(tr) < 4 or (gi not in zusaetzlich and _frei_passt(netz, tr, tol)):
            continue
        teile, offen = [], [(tr, 0)]
        while offen:
            t, tiefe = offen.pop()
            h = (_an_engstelle(netz, t) if _eingeschnuert(netz.T[t]) else None) if tiefe < 6 else None
            if h is None and tiefe < 5:
                h = _halbieren(netz, t)
            if h is None:
                teile = None
                break
            for x in h:
                if _frei_passt(netz, x, tol) and not (gi in zusaetzlich and _eingeschnuert(netz.T[x])):
                    teile.append(x)
                else:
                    offen.append((x, tiefe + 1))
        if not teile:
            continue
        if neu is None:
            neu, label = list(gebiete), np.asarray(label).copy()
        neu[gi] = dict(g, dreiecke=teile[0], flaeche=float(netz.A[teile[0]].sum()))
        for x in teile[1:]:
            eltern[len(neu)] = gi
            label[x] = len(neu)
            neu.append(dict(g, dreiecke=x, flaeche=float(netz.A[x].sum())))
    return (gebiete, label, eltern) if neu is None else (neu, label, eltern)


def baue_koerper(netz, gebiete, label, tol, melder=None, als_rest=(), bei_schlecht_abbrechen=False, ohne_plan=(),
                 teilen=()):
    """Wie `_baue_koerper`; vorher werden Freiformgebiete, die keine Ausgleichsfläche trägt, und die Gebiete in `teilen`
    geteilt (`_freiform_teilen`). Gebietsnummern in info["schlecht"], info["schlecht_ort"], info["flaechenabw"] zeigen danach
    wieder auf die übergebenen Gebiete; info["geteilt"] = Zahl der neuen Teile."""
    g2, l2, eltern = _freiform_teilen(netz, gebiete, label, tol, ausser=set(als_rest), zusaetzlich=set(teilen))
    if not eltern:
        return _baue_koerper(netz, gebiete, label, tol, melder, als_rest, bei_schlecht_abbrechen, ohne_plan)
    oben = {k: v for k, v in eltern.items()}
    # Teilstücke sind neue Gebiete: Kantenplan und Variante „rand“ zuerst (von „ohne Plan“ geerbt lagen sie nicht an den
    # Schnittkanten an und bekamen kein Anzeigenetz, SSBAP)
    op = set(ohne_plan) - set(eltern.values())
    koerper, info = _baue_koerper(netz, g2, l2, tol, melder, als_rest, bei_schlecht_abbrechen, op)
    for k in ("schlecht", "schlecht_ort", "ohne_traeger"):
        if k in info:
            info[k] = {oben.get(x, x) for x in info[k]}
    info["flaechenabw"] = [(t, a, oben.get(x, x)) for t, a, x in info.get("flaechenabw", [])]
    info["geteilt"] = len(eltern)
    return koerper, info


def _baue_koerper(netz, gebiete, label, tol, melder=None, als_rest=(), bei_schlecht_abbrechen=False, ohne_plan=()):
    """
    Erkannte Gebiete → OCCT-Körper (TopoDS_Shape: Solid oder Compound mehrerer Solids). Restflächen (OTHER, oder
    Form ohne gültige Trägerfläche) werden je Dreieck eine ebene Fläche und danach mit ShapeUpgrade_UnifySameDomain
    zusammengefasst. Gebiete in `als_rest` werden ebenso aus Dreiecken gebaut (lokaler Rückfall). Rückgabe: (Körper
    oder None, Info-Dict; info["schlecht"] = Gebiete, deren Fläche ungültig ist oder deren Flächeninhalt um > 5 % vom
    Gebiet abweicht). `bei_schlecht_abbrechen`: schon nach dem Bauen der Flächen (None, info) zurück, wenn eine Fläche im
    Flächeninhalt um > 5 % abweicht (neue Gebiete in info["schlecht"]) – der Aufrufer baut ohnehin neu, der Rest (Schale, Prüfung, Zusammenfassen) wäre
    verloren. `ohne_plan`: Gebiete, deren Kanten und Ecken in den Netzpunkten bleiben (nicht aus dem Kantenplan).
    """
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
    from OCP.Geom import Geom_Plane
    from OCP.ShapeFix import ShapeFix_Face, ShapeFix_Shell, ShapeFix_Solid
    from OCP.ShapeBuild import ShapeBuild_ReShape
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_SOLID, TopAbs_EDGE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Wire, TopoDS_Compound, TopoDS_Solid, TopoDS_Shell
    from OCP.BRep import BRep_Tool
    from OCP.BRepCheck import BRepCheck_Analyzer
    from .brep_vorbereitung import (flaeche_vorbereitet, Abbildung, Ebenenabbildung, ausgleichsflaeche, schnitt,
                                    rand_stuetzen, Netzabbildung)

    T, P = netz.T, netz.P
    info = {"rest_dreiecke": 0, "fehler": [], "max_flaechenabw": 0.0, "flaechenabw": [], "schlecht": set(), "zeit": {}}

    # Ausgleichsflächen über die Runden von _koerper_aus_netz hinweg (gleiches Gebiet, gleiche Randpunkte → gleiche Fläche)
    if not hasattr(netz, "_frei_speicher"):
        netz._frei_speicher = {}
    frei_speicher = netz._frei_speicher

    def _basis_frei(tr):
        """Parameter für die Ausgleichsfläche eines Gebiets: Ausgleichsebene, wenn das Gebiet darüber eindeutig ist,
        sonst (B-STL-2b) die Netzabwicklung (Scheibe oder Ring); None, wenn beides nicht geht."""
        eb_ = Ebenenabbildung(P[np.unique(T[tr])], netz.N[tr])
        if eb_.eindeutig:
            return eb_
        na_ = Netzabbildung(P, T[tr])
        info["netzabbildung"] = info.get("netzabbildung", 0) + na_.ok
        return na_ if na_.ok else None
    _t = [time.perf_counter()]

    def tick(name):
        t1 = time.perf_counter()
        info["zeit"][name] = info["zeit"].get(name, 0.0) + t1 - _t[0]
        _t[0] = t1
        if _MESSEN:
            print(f"    [B-Rep] {name} {info['zeit'][name]:.2f} s", flush=True)
    als_rest = set(als_rest)
    # Topologie-Label: Formgebiete behalten ihr Label, Restdreiecke bekommen je ein eigenes
    traeger = {}
    ausgleich = {}                  # Freiform-Gebiete mit Ausgleichsfläche (BSplineAbbildung), Z11b
    ausgleich_daten = {}            # dazu (Ebenenabbildung, Stützabstand) für den Neuausgleich an den Randkanten (B-STL-2b)
    typ_bau = {}                    # Flächentyp im B-Rep, wo er vom erkannten abweicht (entartete Form → PLANE)
    ebene_bau = {}                  # Ebene (Form) dazu
    for gi, g in enumerate(gebiete):
        if gi in als_rest:
            continue
        tr = g["dreiecke"]
        if g["typ"] != "OTHER" and g["form"] is not None:
            Xg = P[np.unique(T[tr])]
            fo = g["form"]
            radius = {"CYLINDER": lambda: fo.r, "SPHERE": lambda: fo.r, "TORUS": lambda: max(fo.R, fo.r)}.get(
                g["typ"], lambda: 0.0)()
            if radius > 100.0 * netz.diag and _entartet(g["typ"], fo, float(np.ptp(Xg, axis=0).max())):
                # Radius über dem 100-fachen der Bauteildiagonale, praktisch eben (die Erkennung behält eine entartete Form,
                # wenn kein anderer Kandidat bleibt): als Ebene durch die Netzecken bauen, wenn alle ≤ tol liegen (sonst
                # bleibt die erkannte Form; echte Zylinder kleiner Gebiete bleiben Zylinder). Eine „Kugel“ mit
                # r = 36 km (Messhalterung fein, Parameterbereich 1e-7 rad) war gültig, nach der Drehung in den Modellrahmen nicht
                # mehr (Z11b)
                c0 = Xg.mean(axis=0)
                n0 = np.linalg.svd(Xg - c0, full_matrices=False)[2][2]
                if np.abs((Xg - c0) @ n0).max() <= tol:
                    traeger[gi] = Geom_Plane(_pnt(c0), _dir(n0))
                    typ_bau[gi] = "PLANE"
                    ebene_bau[gi] = Ebene(n0, n0 @ c0)
                    continue
            s = _traegerflaeche(g["form"], netz.C[tr], netz.A[tr])
            # Gebiet über Kegelspitze/Kugelpol: gleich aus Dreiecken (ShapeFix baute dort Flächen ohne entartete Kante, die
            # nach dem STEP-Lesen leer waren und als eigene Schale abhingen, Z11b)
            if s is not None and not Abbildung(s, g["typ"]).achsnah(P[np.unique(T[tr])], tol).any():
                traeger[gi] = s
        # Freiform – und (B-STL-2b) Formgebiete ohne Trägerfläche (Kegelspitze, Kugelpol, Kegel fast eben/zylindrisch):
        # dort statt Dreiecken eine Ausgleichsfläche (der Flächentyp geht verloren, die Fläche bleibt eine)
        if gi not in traeger and len(tr) >= FREIFORM_MIN_DREIECKE and (g["typ"] == "OTHER" or g["form"] is not None):
            # Freiform: eine B-Spline-Fläche über der Ausgleichsebene statt je Dreieck einer Ebene (nur wenn das Gebiet
            # über der Ebene eindeutig ist und alle Netzecken ≤ tol liegen; unter 10 Dreiecken ist das Kontrollnetz
            # unterbestimmt, der Flächeninhalt verfehlte die 5 %). B-STL-2b: mit Stützpunkten im Inneren der Dreiecke
            # (die Fläche folgt dem Netz auch zwischen weit auseinanderliegenden Ecken) ist der Ausgleich auch bei
            # kleinen Gebieten bestimmt → ab FREIFORM_MIN_DREIECKE (ein einzelnes Dreieck bleibt eben)
            X = P[np.unique(T[tr])]
            eb = _basis_frei(tr)
            if eb is not None:
                h_st = float(np.ptp(X, axis=0).max()) / STUETZ_TEILUNG
                schl_a = ("ausgleich", tr.tobytes(), tol)
                if schl_a not in frei_speicher:
                    frei_speicher[schl_a] = ausgleichsflaeche(eb, (None, None), X, tol,
                                                              dreiecke=P[T[tr]])
                ab = frei_speicher[schl_a]
                if ab is not None:
                    ausgleich[gi] = ab
                    ausgleich_daten[gi] = (eb, h_st, ab)
                    traeger[gi] = ab.flaeche()
    topo = np.asarray(label, dtype=np.int64).copy()
    ist_tr = np.isin(topo, np.fromiter(traeger.keys(), dtype=np.int64, count=len(traeger)))
    # Splitterdreiecke (Höhe < tol) ohne Trägerfläche dem Nachbargebiet über ihre längste Kante zuschlagen: als eigene
    # Fläche sind sie kleiner als die Toleranz ihrer Ecken und machen den Körper ungültig (Z11b: Messhalterung fein, Dreieck mit
    # Kanten 0,002 mm zwischen zwei Teilen eines Kegels)
    kl = np.linalg.norm(P[T] - P[np.roll(T, 1, axis=1)], axis=1)          # Kante i: Ecke i-1 → i
    hoehe = 2.0 * netz.A / np.maximum(kl.max(axis=1), 1e-300)
    for t in np.nonzero(~ist_tr & (hoehe < tol))[0].tolist():
        kp = netz.kanten_paare
        nb = kp[(kp[:, 0] == t) | (kp[:, 1] == t)].ravel()
        nb = [int(x) for x in nb if x != t and ist_tr[x]]
        if nb:
            # Nachbar mit der längsten gemeinsamen Kante
            def gemeinsam(x):
                g_ = np.intersect1d(T[t], T[x])
                return float(np.linalg.norm(P[g_[0]] - P[g_[1]])) if len(g_) == 2 else 0.0
            x = max(nb, key=gemeinsam)
            topo[t] = topo[x]
            ist_tr[t] = True
    info["splitter"] = int(ist_tr.sum() - np.isin(np.asarray(label), list(traeger)).sum())
    # Gebiete ohne Trägerfläche (ab 2 Dreiecken): sie werden hier still aus Dreiecken gebaut – für den Bericht (B-STL-2b)
    info["ohne_traeger"] = {gi for gi, g in enumerate(gebiete) if gi not in traeger and gi not in als_rest
                            and len(g["dreiecke"]) >= 2}
    rest = np.nonzero(~ist_tr)[0]
    topo[rest] = len(gebiete) + np.arange(len(rest))
    info["rest_dreiecke"] = int(len(rest))

    tick("traeger")
    kasten = _Baukasten(P, tol)
    ketten = _ketten(T, topo)
    tick("ketten")
    # B-STL-2a: Kanten zuerst – exakte Kurven auf den Formen (Schnitt-/Berührkurve, Gerade/Kreis) und Eckpunkte,
    # in denen alle Kanten enden (kanten_aufbau.Kantenplan); Freiform mit Ausgleichsfläche: Form None
    from .kanten_aufbau import Kantenplan
    formen = {gi: (None if gi in ausgleich else ebene_bau.get(gi, gebiete[gi]["form"])) for gi in traeger}
    if not hasattr(netz, "_kanten_speicher"):
        netz._kanten_speicher = {}
    plan = Kantenplan(P, ketten, formen, tol, {gi: gi not in ausgleich for gi in traeger},
                      speicher=netz._kanten_speicher, gesperrt=ohne_plan)
    kasten.plan = plan
    # Schnittstelle für den Flächenbau (B-STL-2b) und die Messung: Plan, Ketten und Formen je Gebiet
    info["kantenplan_daten"] = {"plan": plan, "ketten": ketten, "formen": formen}
    info["kantenplan"] = dict(plan.n_typ)
    tick("kantenplan")
    je_gebiet = {}
    paare = set()
    kurven = []                       # Kurvendaten je Kette (Parameterkurven, brep_vorbereitung)
    schuebe = []                      # Verschiebung Kante ↔ Netzkette je Kette (Kantenplan, Band des Flächeninhalts)
    for i, (idx, g, h) in enumerate(ketten):
        if melder is not None:
            melder(0.70 + 0.10 * i / max(len(ketten), 1), f"Kanten bauen … {i}/{len(ketten)}")
        if _MESSEN and i % 2000 == 0:
            print(f"    [B-Rep] Kanten bauen {i}/{len(ketten)}, {time.perf_counter() - _t[0]:.1f} s seit Schritt", flush=True)
        e = kasten.kante(idx, [gebiete[x]["form"] for x in (g, h) if x in traeger and gebiete[x]["form"] is not None],
                         plan.kurven[i])
        kurven.append(kasten.kurve)
        schuebe.append(plan.kurven[i]["schub"] if plan.kurven[i] is not None else 0.0)
        a, b = int(idx[0]), int(idx[-1])
        je_gebiet.setdefault(g, []).append((a, b, e, True, i))
        je_gebiet.setdefault(h, []).append((b, a, e, False, i))
        paare.add((g, h))
    info["kanten"] = dict(kasten.n_typ)
    tick("kanten")

    B = BRep_Builder()

    def draht(schl, umkehr):
        w = TopoDS_Wire()
        B.MakeWire(w)
        folge = reversed(schl) if umkehr else schl
        for a, b, e, vor, _ in folge:
            B.Add(w, e if vor != umkehr else TopoDS.Edge(e.Reversed()))
        w.Closed(True)
        return w

    faces, face_keys, face_art = [], [], []
    max_tol = max(100 * tol, 1e-3)

    def shapefix_flaeche(schleifen, surf, vz, soll_a):
        """Bisheriger Weg (Rückfall): Fläche aus den Drähten, ShapeFix_Face mit eigenem Kontext; (Abweichung, Fläche)
        oder None. Material liegt links der Drähte bezogen auf die Dreiecksnormale. Zeigt die Flächennormale nach innen
        (Bohrung, Hohlkugel), werden die Drähte umgedreht und die Fläche danach gewendet. Auf periodischen Flächen ist
        die Seite der Begrenzung trotzdem mehrdeutig → beide Umlaufsinne prüfen (Flächeninhalt gegen Gebiet)."""
        best = None
        for umkehr in ((vz < 0), (vz >= 0)):
            try:
                ws = [draht(s, umkehr) for s in schleifen]
                # Inside=False: Umlaufsinn wie übergeben (Inside=True dreht den ersten Draht um, wenn er wie ein Loch
                # umläuft – beim Kreisring ist der erste Draht oft der Innenkreis → Flächeninhalt negativ)
                mf = BRepBuilderAPI_MakeFace(surf, ws[0], False)
                for w in ws[1:]:
                    mf.Add(w)
                if not mf.IsDone():
                    continue
                sf = ShapeFix_Face(mf.Face())
                sf.SetContext(ShapeBuild_ReShape())
                sf.SetPrecision(tol)
                sf.SetMaxTolerance(max_tol)
                sf.Perform()
                f = sf.Face()
                dev = abs(_flaeche(f) / max(soll_a, 1e-300) - 1.0)
                if not _nur_eigene_kanten(f, ws):
                    # ShapeFix hat gemeinsame Kanten ersetzt (Naht, kleine Kanten): die Nachbarflächen kennen sie nicht
                    # (ein gemeinsamer ShapeBuild_ReShape nahm den Nachbarn die Parameterkurven, Z11b) → verworfen
                    dev = float("inf")
            except Exception as ex:                          # noqa: BLE001 – nächster Umlaufsinn
                info["fehler"].append(repr(ex)[:120])
                continue
            if umkehr:
                f = TopoDS.Face(f.Reversed())
            if best is None or dev < best[0]:
                best = (dev, f)
            if dev < 0.02:
                break
        return best

    def rueckfall(tid, schleifen, surf, X, soll_a, vz, kanten_pkt=None, nur_eben=False):
        """Gebiet, dessen vorbereitete Fläche scheitert, mit denselben Kanten (keine neue Runde): zuerst ShapeFix auf
        der erkannten Form (behält den Flächentyp), dann eine Ausgleichsfläche über die (u, v) der Form, zuletzt
        (B-STL-2b) eine Ausgleichsfläche über der Ausgleichsebene – beide mit Stützpunkten in den Dreiecken und auf den
        Randkanten. `nur_eben`: nur der letzte Weg (Spitze/Pol im Gebiet). (Fläche, Art, Abweichung) oder None."""
        tr = gebiete[tid]["dreiecke"]
        Xg = P[np.unique(T[tr])]
        h_st = float(np.ptp(Xg, axis=0).max()) / STUETZ_TEILUNG
        ra = rand_stuetzen([kurven[e[4]] for schl in schleifen for e in schl], h_st)
        if not nur_eben:
            best = shapefix_flaeche(schleifen, surf, vz, soll_a)
            if best is not None and best[0] <= 0.05 and BRepCheck_Analyzer(best[1]).IsValid():
                return best[1], "shapefix", best[0]
            typ = typ_bau.get(tid, gebiete[tid]["typ"])
            abb0 = Abbildung(surf, typ)
            u0, v0 = abb0.uv(X)
            ka, kb_ = (abb0.uv(kanten_pkt[0]), abb0.uv(kanten_pkt[1])) if kanten_pkt is not None else ((None, None), (None, None))
            sch = (schnitt(u0, 0.05, None if ka[0] is None else (ka[0], kb_[0])) if abb0.per_u else None,
                   schnitt(v0, 0.05, None if ka[1] is None else (ka[1], kb_[1])) if abb0.per_v else None)
            if not abb0.achsnah(X, tol).any() and (sch[0] is not None or not abb0.per_u) and                     (sch[1] is not None or not abb0.per_v):
                ab = ausgleichsflaeche(abb0, sch, X, tol, dreiecke=P[T[tr]], rand=ra)
                if ab is not None:
                    f, vi = flaeche_vorbereitet(B, ab.flaeche(), "BSPLINE", schleifen, kurven, soll_a, tol, max_tol, X,
                                                schub=schuebe, abb=ab, max_abw=0.01)
                    if f is not None:
                        return f, "ausgleich", vi["abw"]
        eb = _basis_frei(tr)
        if eb is not None:
            ab = ausgleichsflaeche(eb, (None, None), Xg, tol, dreiecke=P[T[tr]], rand=ra)
            if ab is not None:
                f, vi = flaeche_vorbereitet(B, ab.flaeche(), "BSPLINE", schleifen, kurven, soll_a, tol, max_tol, X,
                                            schub=schuebe, abb=ab, max_abw=0.01)
                if f is not None:
                    info["rueckfall_eben"] = info.get("rueckfall_eben", 0) + 1
                    return f, "ausgleich", vi["abw"]
                info.setdefault("rueckfall_grund", []).append((tid, vi.get("grund")))
        return None

    def freiform_flaeche(tid, schleifen, X, Tt, soll_a, pruefen, varianten=None):
        """Fläche eines Freiformgebiets (B-STL-2b): Variante „rand“ = Ausgleich mit Punkten auf den Randkanten (Gewicht
        wie eine Netzecke, die Fläche liegt an den Kanten an), „netz“ = Ausgleichsfläche nur über Netzecken und
        Dreiecken (aus der Trägerstufe). Flächeninhalt ±1 %. (Fläche, Info, Variante) oder None."""
        eb, h_st, ab0 = ausgleich_daten[tid]
        for var in varianten or FREIFORM_VARIANTEN:
            if var == "rand":
                kv = [kurven[e[4]] for schl in schleifen for e in schl]
                ra_ = rand_stuetzen(kv, h_st)
                schl_a = ("rand", Tt.tobytes(), ra_.tobytes(), tol)
                if schl_a not in frei_speicher:
                    frei_speicher[schl_a] = ausgleichsflaeche(eb, (None, None), X, tol,
                                                              dreiecke=P[Tt], rand=ra_)
                ab = frei_speicher[schl_a]
                if ab is None:
                    continue
            else:
                ab = ab0
            s_ = ab.flaeche()
            f_, vi_ = flaeche_vorbereitet(B, s_, "BSPLINE", schleifen, kurven, soll_a, tol, max_tol, X, schub=schuebe,
                                          abb=ab, pruefen=pruefen, max_abw=0.01)
            if f_ is not None:
                ausgleich[tid], traeger[tid] = ab, s_
                info["freiform_" + var] = info.get("freiform_" + var, 0) + 1
                return f_, vi_, var
            info.setdefault("freiform_grund", []).append((tid, var, vi_.get("grund")))
        return None

    def uebernehmen(f, art, abw, tid, key):
        faces.append(f)
        face_keys.append(key)
        face_art.append(art)
        info["flaechenabw"].append((gebiete[tid]["typ"], abw, tid))
        info["max_flaechenabw"] = max(info["max_flaechenabw"], abw)
        info[art] = info.get(art, 0) + 1

    # vorbereitete Flächen werden am Ende gesammelt geprüft (BRepCheck parallel; je Fläche kostete die Prüfung zwei
    # Drittel des Flächenbaus): (Index in faces, Gebiet, Schleifen, Trägerfläche, Netzecken, Soll-Inhalt, Vorzeichen, Info)
    offen = []
    # (ist Formgebiet, Nummer): Gebiets- und Dreiecksnummern liegen im selben Zahlenraum und dürfen nicht verwechselt werden
    gebiets_ids = [(True, gi) for gi in traeger] + [(False, t) for t in rest.tolist()]
    n_ges = len(gebiets_ids)
    for k, (ist_g, tid) in enumerate(gebiets_ids):
        if melder is not None:
            melder(0.80 + 0.12 * k / max(n_ges, 1), f"Flächen bauen … {k}/{n_ges}")
        if _MESSEN and k % 1000 == 0:
            print(f"    [B-Rep] Flächen bauen {k}/{n_ges}, {time.perf_counter() - _t[0]:.1f} s seit Schritt", flush=True)
        if ist_g:
            g = gebiete[tid]
            surf = traeger[tid]
            tr = g["dreiecke"]
            soll_a = g["flaeche"]
            vz = (float((netz.A[tr] * np.einsum("ij,ij->i", g["form"].normale(netz.C[tr]), netz.N[tr])).sum())
                  if g["form"] is not None else 1.0)
            key = tid
        else:
            t = int(tid)
            surf = Geom_Plane(_pnt(netz.C[t]), _dir(netz.N[t]))
            soll_a = float(netz.A[t])
            vz = 1.0
            key = len(gebiete) + int(np.searchsorted(rest, t))
        schleifen = _drahte(je_gebiet.get(key, []))
        if not schleifen:
            # geschlossene Fläche ohne Rand (ganze Kugel/Torus): natürliche Grenzen. Flächeninhalt prüfen: ein Kegel ohne
            # Randkette ergab eine entartete Fläche (Inhalt 0), die nach dem STEP-Lesen als eigene Schale abhing (Z11b)
            mf = BRepBuilderAPI_MakeFace(surf, 1e-7)
            if mf.IsDone() and abs(_flaeche(mf.Face()) / max(soll_a, 1e-300) - 1.0) <= 0.05:
                f = mf.Face()
                faces.append(f if vz >= 0 else TopoDS.Face(f.Reversed()))
                face_keys.append(key)
                face_art.append("natuerlich")
            else:
                info["fehler"].append(f"{gebiete[tid]['typ'] if ist_g else 'Dreieck'}: kein Rand")
                if ist_g:
                    info["schlecht"].add(tid)
            continue
        if not ist_g:
            if len(schleifen) == 1:
                # Restdreieck: ebene Fläche direkt (Parameterkurven auf Ebenen berechnet OCCT selbst) – ShapeFix und
                # Flächenprüfung je Dreieck kosteten bei großen Freiformnetzen den Großteil der Zeit
                mf = BRepBuilderAPI_MakeFace(surf, draht(schleifen[0], False), False)
                if mf.IsDone():
                    faces.append(mf.Face())
                    face_keys.append(key)
                    face_art.append("dreieck")
                    continue
            best = shapefix_flaeche(schleifen, surf, vz, soll_a)
            if best is None:
                info["fehler"].append("Dreieck: keine Fläche")
            else:
                faces.append(best[1])
                face_keys.append(key)
                face_art.append("shapefix")
            continue
        # Z11b: Parameterkurven, Naht und Umlaufsinn vorab berechnet, Fläche mit BRep_Builder ohne ShapeFix;
        # Kantentoleranz bis zur Grenze, die ShapeFix_Face auch zulässt (Sehnen des Netzes gegen die Fläche)
        if (tid not in ausgleich and typ_bau.get(tid, g["typ"]) in ("CONE", "SPHERE") and len(schleifen) == 1
                and len(schleifen[0]) == 1):
            # Kappe um Spitze/Pol, berandet von einer einzigen geschlossenen Kante: im Speicher gültig, nach dem STEP-Lesen
            # (Parameterkurven neu projiziert) eine leere Fläche, die als eigene Schale abhing (Messhalterung grob, Z11b) →
            # Ausgleichsfläche über der Ebene (B-STL-2b), sonst Dreiecke
            X = P[np.unique(T[tr])]
            r = rueckfall(tid, schleifen, surf, X, soll_a, vz, nur_eben=True)
            if r is not None:
                uebernehmen(*r, tid, key)
                continue
            info["schlecht"].add(tid)
            info["fehler"].append(f"{g['typ']}: Kappe mit einer Randkante")
            continue
        X = P[np.unique(T[tr])]
        Tt = T[tr]
        kanten_pkt = (P[Tt.ravel()], P[np.roll(Tt, -1, axis=1).ravel()])
        if tid in ausgleich:
            # Freiform (B-STL-2b): zuerst neu ausgleichen mit Punkten auf den Randkanten (die Fläche liegt an den Kanten
            # an), sonst die Ausgleichsfläche nur über Netzecken und Dreiecken; Flächeninhalt ±1 %
            # in der Runde nach einem Scheitern (ohne_plan) zuerst die andere Reihenfolge: Messhalterung grob, Gebiet mit 10
            # Dreiecken – „rand“ nach dem STEP-Lesen ungültig, „netz“ gültig (bei einem anderen umgekehrt)
            r2 = freiform_flaeche(tid, schleifen, X, Tt, soll_a, pruefen=False,
                                  varianten=FREIFORM_VARIANTEN[::-1] if tid in ohne_plan else None)
            f, vi = (None, {"grund": "keine Ausgleichsfläche"}) if r2 is None else r2[:2]
            if r2 is not None:
                surf = traeger[tid]
                vi["variante"] = r2[2]
            art = "ausgleich"
        else:
            f, vi = flaeche_vorbereitet(B, surf, typ_bau.get(tid, g["typ"]), schleifen, kurven, soll_a, tol, max_tol, X, schub=schuebe,
                                        ecke=kasten.ecke, pruefen=False, kanten_pkt=kanten_pkt)
            art = "vorbereitet"
        if f is not None:
            offen.append((len(faces), tid, schleifen, surf, X, soll_a, vz, vi, kanten_pkt))
            uebernehmen(f, art, vi["abw"], tid, key)
            continue
        # Grund je Gebiet, das nicht vorbereitet gebaut werden konnte (Zählmodus des Messskripts)
        info.setdefault("nicht_vorbereitet", {}).setdefault(vi.get("grund", "?"), []).append(tid)
        # Spitze/Pol im Gebiet (eine Randschleife, die einmal herumläuft): kein ShapeFix (s. o.), aus Dreiecken
        um_spitze = vi.get("grund", "").startswith("läuft ganz herum, Umlaufzahlen [") and             sorted(abs(int(x)) for x in vi["grund"].split("[")[1].rstrip("]").split(",")) in ([1], [0, 1])
        r = None if tid in ausgleich else rueckfall(tid, schleifen, surf, X, soll_a, vz, kanten_pkt, nur_eben=um_spitze)
        if r is None:
            # Freiform ohne gültige Ausgleichsfläche bzw. Form ohne gültige Fläche → im nächsten Lauf aus Dreiecken
            info["schlecht"].add(tid)
            info["fehler"].append(f"{g['typ']}: keine Fläche ({vi.get('grund')})")
            continue
        uebernehmen(*r, tid, key)

    if offen:
        c = TopoDS_Compound()
        B.MakeCompound(c)
        for o in offen:
            B.Add(c, faces[o[0]])
        an = BRepCheck_Analyzer(c, True, True)
        weg = set()
        for i, tid, schleifen, surf, X, soll_a, vz, vi, kanten_pkt in offen:
            if an.IsValid(faces[i]):
                continue
            for e in vi["kanten"]:                    # Parameterkurven der ungültigen Fläche entfernen
                B.UpdateEdge(e, None, faces[i], tol)
            if tid in ausgleich:
                # ungültig im Verbund: die andere Variante (geprüft)
                r2 = freiform_flaeche(tid, schleifen, X, T[gebiete[tid]["dreiecke"]], soll_a, pruefen=True,
                                      varianten=("netz",) if vi.get("variante") == "rand" else ("rand",))
                r = None if r2 is None else (r2[0], "ausgleich", r2[1]["abw"])
            else:
                r = rueckfall(tid, schleifen, surf, X, soll_a, vz, kanten_pkt)
            info["ungueltig_vorbereitet"] = info.get("ungueltig_vorbereitet", 0) + 1
            if r is None:
                info["schlecht"].add(tid)
                info["fehler"].append(f"{gebiete[tid]['typ']}: Fläche ungültig")
                weg.add(i)
            else:
                faces[i], face_art[i] = r[0], r[1]
        if weg:
            behalten = [i for i in range(len(faces)) if i not in weg]
            faces = [faces[i] for i in behalten]
            face_keys = [face_keys[i] for i in behalten]
            face_art = [face_art[i] for i in behalten]
    tick("flaechen")
    # schlecht = Gebiet ohne Fläche (alle Wege gescheitert) → der Aufrufer baut es aus Dreiecken neu
    if bei_schlecht_abbrechen and info["schlecht"] - als_rest:
        # die Flächen, die erst die STEP-Rundreise als ungültig zeigt, gleich mitnehmen (spart eine weitere Runde)
        try:
            c = TopoDS_Compound()
            B.MakeCompound(c)
            for f in faces:
                B.Add(c, f)
            rf = _step_rundreise_fehler(c, netz, label, gebiete) - als_rest
            info["schlecht"] |= rf
        except Exception as ex:                              # noqa: BLE001 – nur eine Vorabprüfung
            info["fehler"].append(repr(ex)[:120])
        return None, info
    from scipy.spatial import cKDTree
    from OCP.TopAbs import TopAbs_FACE
    baum = cKDTree(netz.C)

    info["schlecht_ort"] = set()

    def gebiet_bei(shape):
        """Formgebiet am Schwerpunkt einer Kante/Fläche (nächstes Dreieck) → info["schlecht_ort"]: zweite Stufe des
        lokalen Rückfalls, wenn keine Fläche mehr nach Flächeninhalt auffällt, der Körper aber offen/ungültig ist."""
        from OCP.GProp import GProp_GProps
        from OCP.BRepGProp import BRepGProp
        gp_ = GProp_GProps()
        if shape.ShapeType() == TopAbs_FACE:
            BRepGProp.SurfaceProperties_s(shape, gp_)
        else:
            BRepGProp.LinearProperties_s(shape, gp_)
        c = gp_.CentreOfMass()
        t = int(baum.query([c.X(), c.Y(), c.Z()])[1])
        if topo[t] in traeger:
            info["schlecht_ort"].add(int(topo[t]))

    def vernaehen():
        """Rückfall: Flächen vernähen, Schalen reparieren, Volumenkörper bilden (None ohne Schale)."""
        if melder is not None:
            melder(0.92, "Flächen vernähen …", sofort=True)
        sew = BRepBuilderAPI_Sewing(min(1e-3 * netz.diag, max(10 * tol, 1e-4)))
        for f in faces:
            sew.Add(f)
        sew.Perform()
        info["freie_kanten"] = int(sew.NbFreeEdges())
        for i in range(1, info["freie_kanten"] + 1):     # offene Kanten: die anliegende Formfläche schließt nicht
            gebiet_bei(sew.FreeEdge(i))
        tick("vernaehen")
        genaeht = sew.SewedShape()
        schalen = []
        ex = TopExp_Explorer(genaeht, TopAbs_SHELL)
        while ex.More():
            fs = ShapeFix_Shell(TopoDS.Shell(ex.Current()))
            fs.Perform()
            schalen.append(fs.Shell())
            ex.Next()
        tick("shapefix_shell")
        if not schalen:
            info["fehler"].append("Vernähen ergab keine Schale")
            return None
        # Körper: Schalen mit positivem Volumen außen, negative als Hohlräume in die umgebende Schale
        solids = []
        for sh in schalen:
            so = TopoDS_Solid()
            B.MakeSolid(so)
            B.Add(so, sh)
            v = _volumen(so)
            solids.append((v, sh, so))
        info["schalen_volumen"] = [s[0] for s in solids]
        # Splitterschalen ohne Volumen (offene Reste beim Vernähen) sind keine Hohlräume
        v_max = max((abs(s[0]) for s in solids), default=0.0)
        solids = [s for s in solids if abs(s[0]) > 1e-6 * v_max] or solids
        aussen = [s for s in solids if s[0] > 0]
        innen = [s for s in solids if s[0] <= 0]
        if not aussen:                                          # Umlaufsinn insgesamt verkehrt
            aussen, innen = [(-v, sh, so) for v, sh, so in innen], []
        koerper = []
        for v, sh, so in sorted(aussen, key=lambda s: -s[0]):
            koerper.append([sh])
        if innen and len(koerper) > 1:
            from OCP.BRepClass3d import BRepClass3d_SolidClassifier
            from OCP.TopAbs import TopAbs_IN
            from OCP.BRep import BRep_Tool
            from OCP.TopAbs import TopAbs_VERTEX
            for v, sh, so in innen:
            # Hohlraum dem kleinsten umgebenden Körper zuordnen (Prüfpunkt: eine Ecke der Hohlraumschale)
                exv = TopExp_Explorer(sh, TopAbs_VERTEX)
                p = BRep_Tool.Pnt_s(TopoDS.Vertex(exv.Current()))
                ziel = 0
                for j, kk in reversed(list(enumerate(koerper))):
                    so2 = TopoDS_Solid()
                    B.MakeSolid(so2)
                    B.Add(so2, kk[0])
                    if BRepClass3d_SolidClassifier(so2, p, 1e-6).State() == TopAbs_IN:
                        ziel = j
                        break
                koerper[ziel].append(sh)
        elif innen:
            koerper[0].extend(sh for _, sh, _ in innen)
        fertig = []
        for kk in koerper:
            so = TopoDS_Solid()
            B.MakeSolid(so)
            for sh in kk:
                B.Add(so, sh)
            sfs = ShapeFix_Solid(so)
            sfs.Perform()
            ex = TopExp_Explorer(sfs.Shape(), TopAbs_SOLID)
            n0 = len(fertig)
            while ex.More():
                fertig.append(TopoDS.Solid(ex.Current()))
                ex.Next()
            if len(fertig) == n0:
                fertig.append(so)          # ShapeFix_Solid gibt bei offener Schale keinen Körper zurück → BRepCheck entscheidet
        if not fertig:
            info["fehler"].append("kein Volumenkörper")
            return None
        if len(fertig) == 1:
            koerper_shape = fertig[0]
        else:
            koerper_shape = TopoDS_Compound()
            B.MakeCompound(koerper_shape)
            for s in fertig:
                B.Add(koerper_shape, s)
        tick("solid")
        return koerper_shape

    def schale_direkt():
        """Schnellweg: die Flächen teilen Ecken und Kanten schon (_Baukasten) → Schale direkt aus den Flächen, ohne
        Vernähen. Nur bei einer zusammenhängenden, geschlossenen Schale ohne fehlende Fläche und nur, wenn der Körper
        gültig ist; sonst None (dann der Weg über Vernähen)."""
        nb = {}
        for g_, h_ in paare:
            nb.setdefault(g_, []).append(h_)
            nb.setdefault(h_, []).append(g_)
        if info["fehler"] or len(set(face_keys)) != len(face_keys) or set(face_keys) != set(nb):
            if _MESSEN:
                print(f"    [B-Rep] direkt: Fehler {len(info['fehler'])}, Flächen {len(face_keys)} (verschieden {len(set(face_keys))}), "
                      f"Gebiete in Kettenpaaren {len(nb)}, ohne Fläche {len(set(nb) - set(face_keys))}, ohne Kette {len(set(face_keys) - set(nb))}", flush=True)
            return None
        gesehen, stapel = {face_keys[0]}, [face_keys[0]]
        while stapel:
            for n_ in nb[stapel.pop()]:
                if n_ not in gesehen:
                    gesehen.add(n_)
                    stapel.append(n_)
        if len(gesehen) != len(nb):
            if _MESSEN:
                print(f"    [B-Rep] direkt: {len(nb) - len(gesehen)} von {len(nb)} Gebieten nicht zusammenhängend (mehrere Schalen)", flush=True)
            return None
        sh = TopoDS_Shell()
        B.MakeShell(sh)
        for f in faces:
            B.Add(sh, f)
        if not BRep_Tool.IsClosed_s(sh):
            if _MESSEN:
                print("    [B-Rep] direkt: Schale nicht geschlossen", flush=True)
            return None
        sh.Closed(True)
        so = TopoDS_Solid()
        B.MakeSolid(so)
        B.Add(so, sh)
        v = netz.volumen()                                  # Flächen folgen dem Umlaufsinn des Netzes (Volumen > 0)
        if v < 0:                                           # Umlaufsinn insgesamt verkehrt
            so = TopoDS_Solid()
            B.MakeSolid(so)
            B.Add(so, TopoDS.Shell(sh.Reversed()))
            v = -v
        info["schalen_volumen"] = [v]
        gl = _gueltig(so)
        if not gl:
            # melden, welche Flächen die direkte Schale ungültig machen (danach Vernähen als Rückfall)
            an = BRepCheck_Analyzer(so, True, True)
            ung = [(k_, a_) for f, k_, a_ in zip(faces, face_keys, face_art) if not an.IsValid(f)]
            info["direkt_ungueltig"] = {"gebiete": sorted(k_ for k_, a_ in ung if k_ < len(gebiete)),
                                        "dreiecke": sum(1 for k_, a_ in ung if k_ >= len(gebiete)),
                                        "art": sorted({a_ for k_, a_ in ung})}
            if _MESSEN:
                print(f"    [B-Rep] direkt: Körper ungültig {info['direkt_ungueltig']}", flush=True)
        return so if gl else None

    koerper_shape = schale_direkt()
    tick("schale")
    info["direkt"] = koerper_shape is not None
    if koerper_shape is not None:
        info["freie_kanten"] = 0
        info["gueltig_vor_vereinigen"] = info["gueltig"] = True       # schale_direkt hat geprüft
        # Vernetzung wie das Anzeige-/Voxelnetz (importer.part_from_solid): eine gültige Fläche ohne Dreiecke fehlt dort,
        # das Netz zum Voxelisieren wäre offen (Messhalterung fein: winzige Kegel-/B-Spline-Flächen, die nur im ganzen Körper
        # mit den geteilten Kanten scheitern, Z11b). Deren Gebiete → Rückfall; Vernetzung danach wieder entfernen.
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        from OCP.BRepTools import BRepTools
        from OCP.TopLoc import TopLoc_Location
        BRepMesh_IncrementalMesh(koerper_shape, 0.01, True, 0.1, True)
        ohne_netz = {k_ for f, k_ in zip(faces, face_keys) if BRep_Tool.Triangulation_s(f, TopLoc_Location()) is None}
        BRepTools.Clean_s(koerper_shape)
        tick("netzprobe")
        if ohne_netz:
            info["ohne_netz"] = len(ohne_netz)
            gebiets_keys = {k_ for k_ in ohne_netz if k_ < len(gebiete)}
            info["schlecht"] |= gebiets_keys
            info["fehler"].append(f"{len(ohne_netz)} Flächen ohne Anzeigenetz ({len(gebiets_keys)} Gebiete)")
            if gebiets_keys - als_rest:
                info["gueltig"] = False                              # der Aufrufer baut diese Gebiete neu
    else:
        koerper_shape = vernaehen()
        if koerper_shape is None:
            return None, info
        info["gueltig_vor_vereinigen"] = info["gueltig"] = _gueltig(koerper_shape)
        tick("brepcheck")
    if not info["gueltig"]:
        # ungültige Flächen im Körper → deren Gebiete lokal aus Dreiecken bauen
        exf = TopExp_Explorer(koerper_shape, TopAbs_FACE)
        while exf.More():
            if not BRepCheck_Analyzer(exf.Current()).IsValid():
                gebiet_bei(exf.Current())
            exf.Next()
    # Zusammenfassen lohnt nur, wenn Restdreiecke wirklich in derselben Ebene liegen (Winkel < 1e-4, Abstand < tol – so
    # fasst UnifySameDomain unten zusammen): ein Rückfall-Gebiet aus einer Ebene ja, die Dreiecke einer Freiform nein
    ist_rest = np.zeros(len(T), dtype=bool)
    ist_rest[rest] = True
    pa, pb = netz.kanten_paare[:, 0], netz.kanten_paare[:, 1]
    rr = ist_rest[pa] & ist_rest[pb]
    pa, pb = pa[rr], pb[rr]
    eben = ((np.abs(netz.N[pa] - netz.N[pb]).max(axis=1) < 1e-4)
            & (np.abs(np.einsum("ij,ij->i", netz.C[pa] - netz.C[pb], netz.N[pa])) < tol))
    info["rest_ebene_paare"] = int(eben.sum())
    if len(rest) and info["rest_ebene_paare"] >= 0.05 * len(rest):
        if melder is not None:
            melder(0.95, "Restflächen zusammenfassen …", sofort=True)
        from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
        # erst mit der Erkennungstoleranz (fasst fast ebene Restdreiecke zusammen), wird der Körper dabei ungültig mit
        # der Standardtoleranz (nur exakt gleiche Ebenen), sonst ohne Zusammenfassen (gemessen Testfile_Komplex fein:
        # tol → 970 statt 1330 Ebenen, aber 231 ungültige Flächen; Standard → 1325, gültig)
        for lin in (tol, None):
            u = ShapeUpgrade_UnifySameDomain(koerper_shape, True, True, True)
            if lin is not None:
                u.SetLinearTolerance(lin)
                u.SetAngularTolerance(1e-4)
            u.Build()
            vereint = u.Shape()
            ok = _gueltig(vereint)
            if ok or not info["gueltig"]:
                koerper_shape, info["gueltig"] = vereint, ok
                info["vereinigt"] = "Toleranz" if lin is not None else "Standard"
                break
    tick("vereinigen")
    return koerper_shape, info


def _flaechen_typen(shape):
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    typ = {GeomAbs_Plane: "PLANE", GeomAbs_Cylinder: "CYLINDER", GeomAbs_Cone: "CONE", GeomAbs_Sphere: "SPHERE",
           GeomAbs_Torus: "TORUS"}
    out = {}
    ex = TopExp_Explorer(shape, TopAbs_FACE)
    while ex.More():
        t = typ.get(BRepAdaptor_Surface(TopoDS.Face(ex.Current())).GetType(), "OTHER")
        out[t] = out.get(t, 0) + 1
        ex.Next()
    return out


# ----------------------------------------------------------------------------------------------------------------
# Einstieg
# ----------------------------------------------------------------------------------------------------------------
def step_ziel(pfad):
    """„<Name>_aus_stl.step“ neben der Netzdatei; ist der Ordner nicht schreibbar, im Temp-Ordner."""
    stamm = os.path.splitext(os.path.basename(pfad))[0] + "_aus_stl.step"
    ordner = os.path.dirname(os.path.abspath(pfad))
    if os.access(ordner, os.W_OK):
        try:
            probe = tempfile.NamedTemporaryFile(dir=ordner, prefix=".fem_probe_", delete=True)
            probe.close()
            return os.path.join(ordner, stamm)
        except OSError:
            pass
    return os.path.join(tempfile.gettempdir(), stamm)


def _nur_gekruemmte_flaechen(koerper):
    """Compound aus allen nicht ebenen Flächen des Körpers (None, wenn es keine gibt)."""
    from OCP.BRep import BRep_Builder
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Plane
    from OCP.TopAbs import TopAbs_FACE
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS, TopoDS_Compound
    B = BRep_Builder()
    c = TopoDS_Compound()
    B.MakeCompound(c)
    n = 0
    ex = TopExp_Explorer(koerper, TopAbs_FACE)
    while ex.More():
        f = TopoDS.Face(ex.Current())
        if BRepAdaptor_Surface(f).GetType() != GeomAbs_Plane:
            B.Add(c, f)
            n += 1
        ex.Next()
    return c if n else None


def _step_rundreise_fehler(koerper, netz, label, gebiete, gruendlich=False):
    """Körper als STEP schreiben und wieder lesen; Gebiete (mit Form) unter den danach ungültigen Flächen (Zuordnung
    über das nächste Dreieck zum Flächenschwerpunkt). Leere Menge = gültig. Z9: standardmäßig nur die nicht ebenen
    Flächen (die Gültigkeit einer Fläche nach dem Lesen hängt nur von ihrer Trägerfläche und ihren Rändern ab; Komplex
    fein: 4 000 Flächen, davon rund 150 nicht eben, 13 s → ~1 s); `gruendlich`: ganzer Körper wie bisher."""
    from OCP.STEPControl import STEPControl_Writer, STEPControl_Reader, STEPControl_AsIs
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    from scipy.spatial import cKDTree
    if not gruendlich:
        koerper = _nur_gekruemmte_flaechen(koerper)
        if koerper is None:
            return set()
    fd, pfad = tempfile.mkstemp(suffix=".step")
    os.close(fd)
    try:
        w = STEPControl_Writer()
        w.Transfer(koerper, STEPControl_AsIs)
        if w.Write(pfad) != IFSelect_RetDone:
            return set()
        r = STEPControl_Reader()
        if r.ReadFile(pfad) != IFSelect_RetDone:
            return set()
        r.TransferRoots()
        sh = r.OneShape()
    finally:
        try:
            os.remove(pfad)
        except OSError:
            pass
    an = BRepCheck_Analyzer(sh, True, True)
    # Vernetzung wie das Anzeige-/Voxelnetz (importer.part_from_solid: export_stl, relativ 0,01, 0,1 rad): eine Fläche ohne
    # Dreiecke fehlt dort, das Netz für das Voxelisieren wäre offen (Messhalterung fein: 4 gültige Flächen ohne Netz, Z11b)
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS
    BRepMesh_IncrementalMesh(sh, 0.01, True, 0.1, True)
    # Flächen ohne Inhalt nach dem Lesen (entartet, hängen als eigene Schale ab) oder ohne Netz zählen wie ungültige
    leer = []
    ex = TopExp_Explorer(sh, TopAbs_FACE)
    while ex.More():
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(ex.Current(), g)
        if g.Mass() <= 1e-12 * netz.diag ** 2 or                 BRep_Tool.Triangulation_s(TopoDS.Face(ex.Current()), TopLoc_Location()) is None:
            leer.append(ex.Current())
        ex.Next()
    if an.IsValid() and not leer:
        return set()
    baum = cKDTree(netz.C)
    out = set()
    for f in leer:
        BRepGProp.LinearProperties_s(f, g := GProp_GProps())
        c = g.CentreOfMass()
        gi = int(label[int(baum.query([c.X(), c.Y(), c.Z()])[1])])
        if gi >= 0:                                 # auch Freiform (Ausgleichsfläche) → im nächsten Lauf Dreiecke
            out.add(gi)
    ex = TopExp_Explorer(sh, TopAbs_FACE)
    while ex.More():
        if not an.IsValid(ex.Current()):
            g = GProp_GProps()
            BRepGProp.SurfaceProperties_s(ex.Current(), g)
            c = g.CentreOfMass()
            gi = int(label[int(baum.query([c.X(), c.Y(), c.Z()])[1])])
            if gi >= 0 and gebiete[gi]["form"] is not None:
                out.add(gi)
        ex.Next()
    return out


def _koerper_aus_netz(netz, melder, gruendlich=False):
    """Ein geschlossener Körper (Netz) → (TopoDS-Körper, Bericht). melder(anteil 0…1 dieses Körpers, text).
    `gruendlich`: STEP-Rundreise über den ganzen Körper statt nur über die nicht ebenen Flächen (Z9)."""
    netz.pruefe_geschlossen()
    netz.orientiere()
    melder(0.05, f"Flächen erkennen ({len(netz.T)} Dreiecke) …", True)

    def melder_erk(anteil, text, sofort=False):
        melder(0.05 + 0.65 * anteil, text, sofort)
    gebiete, label, erk = erkenne_flaechen(netz, melder=melder_erk)
    b = {"dreiecke": int(len(netz.T)), "gebiete": len(gebiete),
         "restflaechen": sum(1 for g in gebiete if g["typ"] == "OTHER"), "tol_d": erk.tol_d, "sigma": erk.sigma,
         "volumen_netz": abs(netz.volumen()), "facettiert": False, "grund": ""}
    tol = max(erk.tol_d, 1e-7 * netz.diag)
    # Gebiete, deren Fläche ungültig wird oder deren Flächeninhalt nicht zum Gebiet passt (meist Bruchstücke mit
    # unsinnigen Formparametern), werden aus ebenen Dreiecken gebaut und der Körper neu zusammengesetzt (≤ 6 Runden).
    # Vorher eine Stufe ohne Kantenplan (B-STL-2a): ein Gebiet, das mit den geplanten Kanten scheitert, bekommt zuerst
    # wieder die Netzkanten (`ohne_plan`) und wird erst danach aus Dreiecken gebaut (Messhalterung grob: zerfallene
    # Zylinderflächen 143 ohne Plan, 278 mit Plan ohne diese Stufe)
    als_rest, ohne_plan, teilen = set(), set(), set()
    for runde in range(7):
        try:
            koerper, info = baue_koerper(netz, gebiete, label, tol, melder=melder, als_rest=als_rest,
                                         bei_schlecht_abbrechen=runde < 6, ohne_plan=ohne_plan, teilen=teilen)
        except ImportAbbruch:
            raise
        except Exception as ex:                              # noqa: BLE001 – Rückfall auf den facettierten Körper
            koerper, info = None, {"fehler": [repr(ex)[:200]], "gueltig": False, "schlecht": set()}
        ok = (koerper is not None and info.get("gueltig") and info["max_flaechenabw"] <= 0.05
              and not info.get("freie_kanten"))
        if ok:
            # gültig im Speicher heißt nicht gültig nach STEP schreiben/lesen (Testfile_Komplex fein: ein Torus) –
            # geprüft wird, was der Nutzer lädt
            fehl = _step_rundreise_fehler(koerper, netz, label, gebiete, gruendlich) - als_rest
            if not fehl and not gruendlich:
                # dann der ganze Körper (B-STL-2b): eine Fläche kann für sich ein Anzeigenetz bekommen und im ganzen Körper
                # nicht (gemeinsame Kanten mit den ebenen Nachbarn) – SSBAP: 2 Löcher in der Oberfläche
                fehl = _step_rundreise_fehler(koerper, netz, label, gebiete, True) - als_rest
            if fehl:
                ok = False
                info["schlecht"] = info.get("schlecht", set()) | fehl
                info["gueltig"] = False
        neu = info.get("schlecht", set()) - als_rest
        if not neu and not ok:
            neu = info.get("schlecht_ort", set()) - als_rest   # offen/ungültig ohne auffällige Fläche
        if runde == 6 or not neu or ok:
            break
        if runde >= 5:
            # späte Runden (B-STL-2b): gleich aus Dreiecken – sonst reichen die 7 Runden nicht und der ganze Körper wird
            # facettiert (SSBAP: Torus erst in Runde 5 nach dem STEP-Lesen auffällig, Runde 6 ohne Kantenplan scheiterte)
            als_rest |= neu
        else:
            # Freiform, die auch ohne Kantenplan scheiterte: erst teilen (eingeschnürter Rand, B-STL-2b), dann Dreiecke
            frei = {g for g in neu & ohne_plan if gebiete[g]["typ"] == "OTHER" and g not in teilen}
            teilen |= frei
            als_rest |= (neu & ohne_plan) - frei
        ohne_plan |= neu
    b["als_rest"] = len(als_rest)
    b["restflaechen"] += len(als_rest)
    # B-STL-2b: welche Gebiete trotz aller Wege aus Dreiecken gebaut wurden (Nummer wie in der Tabelle des STL-Fensters)
    b["aus_dreiecken"] = [(int(gi) + 1, gebiete[gi]["typ"], int(len(gebiete[gi]["dreiecke"])))
                          for gi in sorted(als_rest | set(info.get("ohne_traeger", ())))]
    b["brep"] = {k: v for k, v in info.items() if k not in ("flaechenabw", "schlecht")}
    vol = abs(_volumen(koerper)) if koerper is not None else float("nan")
    # Plausibel: gültig, Volumen und Flächeninhalte je Fläche wie das Netz (± 5 %; grobe Netze verlieren an gekrümmten
    # Flächen durch Sehnen bis ~2 %, eine falsch getrimmte periodische Fläche weicht um ein Vielfaches ab)
    grund = None
    if koerper is None:
        grund = "kein Körper (" + "; ".join(info.get("fehler", [])[:2]) + ")"
    elif not info.get("gueltig"):
        grund = "Prüfung (BRepCheck) nicht bestanden"
    elif not abs(vol / max(b["volumen_netz"], 1e-300) - 1.0) <= 0.05:
        grund = f"Volumen {vol:.6g} statt {b['volumen_netz']:.6g} mm³"
    elif info.get("max_flaechenabw", 0.0) > 0.05:
        grund = f"Flächeninhalt einer Fläche um {100 * info['max_flaechenabw']:.0f} % falsch"
    if grund is not None:
        melder(0.93, "Rückfall: facettierter Körper …", True)
        import pyvista as pv
        from src.geometry.importer import mesh_to_solid
        solid, inf2 = mesh_to_solid(pv.PolyData(netz.P, np.c_[np.full(len(netz.T), 3), netz.T].ravel()))
        if not inf2["gueltig"]:
            raise ValueError(f"Aus dem Netz ließ sich kein gültiger Körper bauen ({grund}; auch der facettierte "
                             "Körper besteht die Prüfung nicht).")
        koerper = solid.wrapped
        vol = abs(inf2["volumen"])
        b["facettiert"] = True
        b["grund"] = grund
    b["volumen"] = vol
    b["typen"] = _flaechen_typen(koerper)
    return koerper, b


def stl_to_step(pfad, ziel=None, fortschritt=None, gruendlich=False):
    """
    Netzdatei (.stl/.obj) → STEP-Datei mit erkannten Flächen; mehrere Körper in einer Datei (Baugruppe, auch
    berührend) werden getrennt und als Baugruppe geschrieben. fortschritt(anteil, text) → False bricht ab
    (ImportAbbruch). Ein Körper, dessen erkannte Flächen keinen gültigen Körper ergeben, wird facettiert übernommen
    (jede Facette eine Ebene) und im Bericht genannt. `gruendlich`: STEP-Rundreise-Prüfung über den ganzen Körper
    (Standard: nur nicht ebene Flächen, deutlich schneller).
    Rückgabe: (STEP-Pfad, Bericht-Dict: datei, step, dreiecke, koerper (Liste je Körper), typen (Flächen je Typ),
    flaechen, restflaechen, facettiert (Anzahl Körper), meldung, zeit_s).
    """
    from build123d import Solid, Compound, export_step
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    melder = _Melder(fortschritt)
    t0 = time.perf_counter()
    melder(0.0, "Netz lesen …", sofort=True)
    P, T = lese_netz(pfad)
    vb = {}
    P, T = verschmelze(P, T, bericht=vb)
    teile = zerlege_koerper(P, T)
    a_ges = float(len(T))
    stamm = os.path.splitext(os.path.basename(pfad))[0]
    solids, berichte, a0 = [], [], 0.0
    for i, tris in enumerate(teile):
        a1 = a0 + len(tris) / a_ges
        vor = f"Körper {i + 1}/{len(teile)}: " if len(teile) > 1 else ""

        def melder_k(anteil, text, sofort=False, a0=a0, a1=a1, vor=vor):
            melder(0.02 + 0.95 * (a0 + (a1 - a0) * anteil), vor + text, sofort)
        try:
            k, b = _koerper_aus_netz(Netz(P, T[tris]), melder_k, gruendlich)
        except ValueError as ex:
            raise ValueError(f"{vor}{ex}") if vor else ex
        berichte.append(b)
        ex_ = TopExp_Explorer(k, TopAbs_SOLID)
        while ex_.More():
            so = Solid(TopoDS.Solid(ex_.Current()))
            try:
                so.label = stamm if len(teile) == 1 else f"{stamm}_{i + 1}"
            except Exception:                                # noqa: BLE001
                pass
            solids.append(so)
            ex_.Next()
        a0 = a1
    typen = {}
    for b in berichte:
        for t, n in b["typen"].items():
            typen[t] = typen.get(t, 0) + n
    n_fac = sum(1 for b in berichte if b["facettiert"])
    meldung = ""
    if n_fac:
        wer = "Das Bauteil wurde" if len(berichte) == 1 else f"{n_fac} von {len(berichte)} Körpern wurden"
        gruende = "; ".join(sorted({b["grund"] for b in berichte if b["facettiert"]}))
        meldung = (f"Die erkannten Flächen ergaben keinen gültigen Körper ({gruende}). {wer} facettiert übernommen: "
                   "jede Facette ist eine eigene ebene Fläche, Bohrungen und Radien sind nicht als Zylinder wählbar.")
    bericht = {"datei": os.path.abspath(pfad), "dreiecke": int(len(T)), "koerper": berichte, "typen": typen,
               "flaechen": int(sum(typen.values())), "restflaechen": sum(b["restflaechen"] for b in berichte),
               "aus_dreiecken": [x for b in berichte for x in b.get("aus_dreiecken", [])],
               "facettiert": n_fac, "meldung": meldung, "geflickt": vb.get("geflickt", 0)}
    ziel = ziel or step_ziel(pfad)
    melder(0.97, "STEP schreiben …", sofort=True)
    form = solids[0] if len(solids) == 1 else Compound(children=solids)
    if export_step(form, ziel) is False:
        raise RuntimeError(f"Die STEP-Datei konnte nicht geschrieben werden:\n{ziel}")
    bericht["step"] = ziel
    bericht["zeit_s"] = time.perf_counter() - t0
    melder(1.0, "fertig", sofort=True)
    return ziel, bericht


def bericht_text(b):
    """Kurzer Bericht für den Nutzer nach dem Import."""
    teile = [f"{n} {TYP_NAMEN.get(t, t)}" for t, n in sorted(b.get("typen", {}).items(), key=lambda x: RANG.get(x[0], 9))]
    zeilen = [f"{os.path.basename(b.get('datei', ''))}: {b.get('dreiecke', 0)} Dreiecke → {b.get('flaechen', 0)} Flächen "
              f"({', '.join(teile)}), {b.get('zeit_s', 0.0):.1f} s."]
    if len(b.get("koerper", [])) > 1:
        zeilen.append(f"{len(b['koerper'])} Körper (Baugruppe).")
    if b.get("facettiert"):
        zeilen.append(b.get("meldung", ""))
    if len(b.get("koerper", [])) > b.get("facettiert", 0):
        if b.get("restflaechen"):
            zeilen.append(f"{b['restflaechen']} Restbereiche ohne erkannte Regelfläche wurden als Freiformflächen "
                          "gebaut.")
        if b.get("aus_dreiecken"):
            nr = ", ".join(f"Nr. {n} ({TYP_NAMEN.get(t, t)}, {d} Dreiecke)" for n, t, d in b["aus_dreiecken"][:8])
            zeilen.append(f"{len(b['aus_dreiecken'])} Gebiete ließen sich nicht als eine Fläche bauen und bestehen aus "
                          f"ebenen Facetten: {nr}{' …' if len(b['aus_dreiecken']) > 8 else ''}.")
        zeilen.append("Erkannte Flächen lassen sich in „Geometrie anpassen“ teilen und zusammenfügen.")
    if b.get("geflickt"):
        zeilen.append(f"{b['geflickt']} kleine Netzfehler (Splitterdreiecke, Löcher ≤ 1 % der Bauteilgröße) wurden "
                      "geschlossen.")
    zeilen.append(f"Gespeichert als STEP: {b.get('step', '')}")
    return "\n".join(zeilen)
