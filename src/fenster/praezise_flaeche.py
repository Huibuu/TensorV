"""RW1 (N121): Ergebnisfläche des Exact-Ergebnisses ohne erneutes Extrahieren je Inkrement.

Das Tet10-Netz ist in allen Inkrementen, Schritten und Lastfällen dasselbe, nur die Feldwerte ändern sich. Die Fläche
(`extract_surface` mit quadratischer Unterteilung) interpoliert die Knotenfelder linear mit festen Gewichten. Diese Gewichte
werden einmal ermittelt (Färbung der Oberflächenknoten: Knoten derselben Seitenfläche bekommen verschiedene Farben, je Farbe
ein Anzeige- und ein Nummernfeld → je Flächenpunkt Gewicht und Knotennummer) und danach je Inkrement als dünn besetzte
Matrix angewandt (statt 13 ms Extrahieren + 10 ms Normalen je Inkrement ca. 1 ms).

Sicherung: Beim Aufbau wird die Fläche mit den echten Feldern beider Wege verglichen (alle Knoten- und Zellfelder); weicht
etwas ab (relativ > 1e-9, NaN-Muster anders), gibt es keine Vorlage und der bisherige Weg gilt."""

import numpy as np
import pyvista as pv
from scipy import sparse

_VTK_TET10 = 24
# Seitenflächen des quadratischen Tetraeders (VTK-Reihenfolge der Knoten 0–9): Ecken + Kantenmitten
_FLAECHEN = ((0, 1, 2, 4, 5, 6), (0, 1, 3, 4, 8, 7), (1, 2, 3, 5, 9, 8), (0, 2, 3, 6, 9, 7))


def _randflaechen(g):
    """Seitenflächen (n, 6) der Netzoberfläche aus der Tet10-Konnektivität von `g`; None, wenn nicht nur Tet10."""
    cd = g.cells_dict
    if set(cd.keys()) != {_VTK_TET10}:
        return None
    tets = np.asarray(cd[_VTK_TET10], dtype=np.int64)
    alle = np.concatenate([tets[:, list(f)] for f in _FLAECHEN], axis=0)
    ecken = np.sort(alle[:, :3], axis=1)
    _, idx, anz = np.unique(ecken, axis=0, return_index=True, return_counts=True)
    return alle[idx[anz == 1]]


def _faerben(fl, n_knoten):
    """Farbe je Oberflächenknoten (−1 sonst), Knoten einer gemeinsamen Seitenfläche haben verschiedene Farben."""
    knoten = np.unique(fl)
    zeilen = np.repeat(np.arange(len(fl)), fl.shape[1])
    inz = sparse.csr_matrix((np.ones(len(zeilen)), (zeilen, fl.ravel())), shape=(len(fl), n_knoten))
    nachbar = (inz.T @ inz).tocsr()                       # Knoten × Knoten: gemeinsame Seitenfläche
    farbe = np.full(n_knoten, -1, dtype=np.int64)
    ip, ind = nachbar.indptr, nachbar.indices
    for k in knoten:
        belegt = farbe[ind[ip[k]:ip[k + 1]]]
        belegt = set(belegt[belegt >= 0].tolist())
        c = 0
        while c in belegt:
            c += 1
        farbe[k] = c
    return farbe


def _gleich(a, b):
    """a (Gewichte) gegen b (VTK): VTK rechnet auch Knoten mit Gewicht 0 mit und macht deshalb an der Grenze zu NaN-Gebieten
    (starre Bauteile) einen Streifen mehr NaN; die Gewichte sind dort richtiger. Erlaubt: NaN in a nur, wo auch b NaN ist, und
    höchstens 2 % der Punkte mit NaN nur in b; alle gemeinsamen endlichen Werte ≤ 1e-9 gleich."""
    a, b = np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)
    if a.shape != b.shape:
        return False
    na, nb = np.isnan(a), np.isnan(b)
    if (na & ~nb).any() or (nb & ~na).sum() > 0.02 * max(a.size, 1):
        return False
    m = ~na & ~nb
    if not m.any():
        return True
    return float(np.abs(a[m] - b[m]).max()) <= 1e-9 * max(float(np.abs(b[m]).max()), 1e-12)


_GANZ = ("rint", "floor", "trunc")                        # Rundung ganzzahliger Felder (wie VTK, beim Aufbau geprüft)


def _anwenden(W, a, art, modus):
    """Knotenfeld `a` mit den Gewichten auf die Fläche; ganzzahlige Felder je nach `modus` gerundet."""
    x = np.asarray(W @ np.asarray(a, dtype=np.float64))
    if modus != "f":
        x = getattr(np, modus)(x)
    return x.astype(art, copy=False)


def _nein(surf0, grund):
    print(f"Flächenvorlage (Exact) nicht verwendet: {grund}")
    return surf0, None


def vorlage(g, sub, frei=lambda nm: False):
    """Vorlage der Fläche für das Netz von `g` und die Unterteilung `sub`: Fläche mit den Feldern von `g`, Gewichte, Zellnummern;
    `(surf0, vorlage)` oder `(surf0, None)`, wenn die Gewichte die Fläche nicht auf 1e-9 treffen. `surf0` ist die vollwertige
    Fläche des bisherigen Wegs (nur die Normalen fehlen noch)."""
    surf0 = g.extract_surface(nonlinear_subdivision=sub)
    try:
        fl = _randflaechen(g)
        if fl is None or len(fl) == 0:
            return _nein(surf0, "keine reinen Tet10 oder keine Randflächen")
        n = g.n_points
        farbe = _faerben(fl, n)
        k = int(farbe.max()) + 1
        gt = pv.UnstructuredGrid(g.cells, g.celltypes, g.points)
        ids = np.arange(n, dtype=np.float64) + 1.0
        gt.cell_data["tetnr"] = np.arange(g.n_cells, dtype=np.int64)
        for c in range(k):
            ind = (farbe == c).astype(np.float64)
            gt.point_data[f"w{c}"] = ind
            gt.point_data[f"n{c}"] = ind * ids
        st = gt.extract_surface(nonlinear_subdivision=sub)
        m = st.n_points
        zl, sp, wt = [], [], []
        for c in range(k):
            w = np.asarray(st.point_data[f"w{c}"], dtype=np.float64)
            nn = np.asarray(st.point_data[f"n{c}"], dtype=np.float64)
            j = np.flatnonzero(np.abs(w) > 1e-12)
            zl.append(j)
            sp.append(np.rint(nn[j] / w[j]).astype(np.int64) - 1)
            wt.append(w[j])
        W = sparse.csr_matrix((np.concatenate(wt), (np.concatenate(zl), np.concatenate(sp))), shape=(m, n))
        if float(np.abs(np.asarray(W.sum(axis=1)).ravel() - 1.0).max()) > 1e-9:
            return _nein(surf0, f"Gewichtssumme ungleich 1 (max. Abweichung {float(np.abs(np.asarray(W.sum(axis=1)).ravel() - 1.0).max()):.3g}, Farben {k}, Punkte {m})")
        v = {"W": W, "n_pkt": n, "n_zellen": g.n_cells, "orig": None, "zellen": None, "normalen": None}
        if "tetnr" in st.cell_data:
            v["orig"] = np.asarray(st.cell_data["tetnr"], dtype=np.int64)
            if len(v["orig"]) != surf0.n_cells:
                return _nein(surf0, "Zellzahl der Vorlage weicht ab")
        v["arten"] = {}
        # Probe gegen den bisherigen Weg: alle Knoten- und Zellfelder
        for nm in g.point_data.keys():
            a = np.asarray(g.point_data[nm])
            if a.shape[0] != n or a.dtype.kind not in "fiu":
                return _nein(surf0, f"Knotenfeld {nm} Art {a.dtype}")
            ist = surf0.point_data[nm]
            modus = None
            for mod in (("f",) if a.dtype.kind == "f" else _GANZ):
                if frei(nm) or _gleich(_anwenden(W, a, ist.dtype, mod), ist):
                    modus = mod
                    break
            if modus is None:
                return _nein(surf0, f"Knotenfeld {nm} weicht ab")
            v["arten"][nm] = (ist.dtype, modus)
        for nm in g.cell_data.keys():
            if v["orig"] is None or nm not in surf0.cell_data:
                return _nein(surf0, f"Zellfeld {nm} fehlt")
            if not _gleich(np.asarray(g.cell_data[nm])[v["orig"]], surf0.cell_data[nm]):
                return _nein(surf0, f"Zellfeld {nm} weicht ab")
        return surf0, v
    except Exception as e:                                   # noqa: BLE001 – dann bisheriger Weg
        print(f"Flächenvorlage (Exact) nicht möglich: {e}")
        return surf0, None


def aus_vorlage(vorl, g, flaeche0):
    """Fläche für die Felder von `g` aus der Vorlage; `flaeche0`: Fläche der Vorlage (liefert Geometrie). None, wenn `g` nicht
    zur Vorlage passt oder ein Feld nicht gewichtet werden kann (dann bisheriger Weg)."""
    if g.n_points != vorl["n_pkt"] or g.n_cells != vorl["n_zellen"]:
        return None
    W = vorl["W"]
    surf = flaeche0.copy(deep=True)
    for nm in list(surf.point_data.keys()):                  # Felder der Vorlage, die dieses Inkrement nicht hat, entfernen
        if nm not in g.point_data and nm not in ("Normals", "vtkOriginalPointIds"):
            del surf.point_data[nm]
    for nm in list(surf.cell_data.keys()):
        if nm not in g.cell_data and nm != "vtkOriginalCellIds":
            del surf.cell_data[nm]
    for nm in g.point_data.keys():
        a = np.asarray(g.point_data[nm])
        if a.shape[0] != vorl["n_pkt"] or a.dtype.kind not in "fiu" or nm not in vorl["arten"]:
            return None
        art, modus = vorl["arten"][nm]
        surf.point_data[nm] = _anwenden(W, a, art, modus)
    for nm in g.cell_data.keys():
        if vorl["orig"] is None:
            return None
        surf.cell_data[nm] = np.asarray(g.cell_data[nm])[vorl["orig"]]
    return surf
